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

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Source` | Enum distinguishing the original buffer from the add buffer |
| `Piece` | One span: source, start offset, length |
| `PieceTable` | The buffer: piece list, insert, delete, substring, coalescing |
| `Selection` | Anchor and head, with derived start, end, length and emptiness |
| `Document` | Buffer plus caret plus selection; the state commands mutate |
| `EditCommand` | Abstract do/undo pair including caret restoration |
| `InsertText` | Inserts a string at an offset; undo deletes it |
| `DeleteRange` | Deletes a range, capturing the removed text so undo can restore it |
| `MacroCommand` | Composite of commands that execute forward and undo in reverse |
| `UndoStack` | Undo and redo stacks with a depth limit and redo invalidation |
| `SearchStrategy` | Abstract needle matching, plus `find_all` built on `find` |
| `PlainSearch` | Case-sensitive matching |
| `CaseInsensitiveSearch` | Case-folded matching |
| `Editor` | Facade: navigation, editing, find/replace, undo/redo |
| `PositionError` | Raised for an offset or range outside the document |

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

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — the document is a string, undo is a snapshot

`text = text[:pos] + typed + text[pos:]`, and before each edit push a copy of the whole document
onto a list. Correct, obvious, and about fifteen lines.

**What breaks.** Both halves are O(document). Typing one character into a 2 MB file copies 2 MB to
insert and another 2 MB to snapshot, so a paragraph of typing moves gigabytes and the caret lags
behind the keyboard.

### V2 — a piece table over append-only buffers

Keep the original text immutable, append every typed run to a second buffer, and represent the
document as an ordered list of `Piece` spans. Inserting at offset 9 splits one span into three —
a list splice, no character copying. Consecutive keystrokes extend the previous piece instead of
adding one, so typing does not grow the list per character.

**What breaks.** Undo is still a snapshot, now of the piece list, and it records state rather than
intent. It cannot restore the caret to where the user's hand was, and it has no idea that "type
over a selection" was one gesture.

### V3 — every mutation is a command that knows its inverse

`InsertText` and `DeleteRange` each store their position, their payload and the caret from before
they ran. `PieceTable.delete` returns the removed text precisely so the command can put it back.
`UndoStack` holds two stacks and clears redo on a new edit.

**What breaks.** `replace_all("red", "blue")` over three hits pushes six commands. Undo takes six
keystrokes and walks through states the user never saw — `blue car, red bike, red van`. Typing over
a selection has the same defect at size two.

### V4 — commands that contain commands

`MacroCommand` is an `EditCommand` holding a list of them, undoing in reverse because each undo
shifts the offsets of the ones before it. Replace-all and replace-selection both become one entry.
`SearchStrategy` splits out separately, since match-case is a matching question, not an edit.

**What it costs.** Reading is now the slow direction: `text()` walks every piece and joins, and
`substring` materialises the whole document first. The add buffer never shrinks, so deleted text
stays resident. And history is capped at 500 commands, dropping the oldest silently — the
alternative is unbounded memory, and neither answer is free.

## Design patterns

**Command** is the backbone. `InsertText` and `DeleteRange` each capture exactly what is needed to
reverse themselves - the insert knows its text, the delete captures what it removed at execution
time, and both record the caret before the edit. That last detail is what makes undo feel correct:
restoring text without restoring the caret leaves the user looking at the wrong part of the
document. Because every mutation goes through `UndoStack.apply`, there is no path that changes the
document without becoming undoable, which is the property you want to be structural rather than
disciplined.

**Composite** is `MacroCommand`. It is an `EditCommand` holding `EditCommand`s, so a macro can
contain macros, and its `undo` walks its children in reverse - which is mandatory, because
undoing edits in forward order applies them at offsets that the later edits have already shifted.
Replace-all and replace-selection both use it, and the demo asserts that a three-hit replace-all
adds exactly one entry to the undo stack.

**Strategy** is `SearchStrategy`. Case sensitivity is the axis the editor actually varies along,
and making it an object rather than a boolean means whole-word and regular-expression search are
new classes rather than new branches. `find_all` living on the base class as a loop over `find` is
the small win: every strategy gets replace-all for free.

**Facade** is `Editor`. The UI calls `type_text`, `backspace`, `find_next`, `undo`; it never
constructs a command, touches the piece list, or reasons about offsets. That boundary is what lets
the buffer be swapped for a rope later without touching a single call site.

## Key decisions and trade-offs

I chose a piece table over a gap buffer. A gap buffer is simpler and faster for the dominant
pattern - typing at one position - because the gap sits at the cursor and insertion is a single
write. It loses on two things: moving the cursor a long way means moving the gap, which is a memmove
proportional to the distance, and the original text is mutated, so undo has to store copies. The
piece table makes edits position-independent, never copies the original, and gives undo the deleted
bytes for free because they are still sitting in a buffer nobody trimmed. I would flip to a gap
buffer for a terminal editor on small files where simplicity dominates, and to a rope for a system
that needs O(log n) random access with concurrent structural sharing.

I chose a flat list of pieces over a balanced tree of them. That makes `_split_at` and `text()`
O(p) in the piece count, and p grows as editing fragments the document. The mitigation in the code
is coalescing: consecutive keystrokes at the end of the previous added span extend that span rather
than appending a new one, so typing a paragraph produces one piece rather than four hundred - the
demo asserts exactly this. The real fix is a balanced tree keyed by cumulative length, giving
O(log p) location and O(log p) splice, and that is the first change I would make if this had to
handle a large file with scattered edits.

I chose to have `text()` rebuild the whole string on every call, and to implement `substring` and
search on top of it. That is O(n) per read and it is the deliberate simplification in this file: it
keeps the piece table's writing logic - which is the part worth studying - uncluttered by an
iterator protocol. A production version reads through the pieces directly and searches
piece-by-piece with a carry-over window for matches that straddle a boundary, and it caches the
assembled text with a version counter for invalidations. I would name this in the room rather than
let the interviewer find it.

I chose to make replace-all one `MacroCommand` built against pre-edit offsets with a running shift.
The alternative - recompute the next match after each replacement - is more obviously correct and
is quadratic when the replacement contains the needle (`replace("a", "aa")` never terminates in the
naive form). Computing all match positions first and shifting by the accumulated length delta is
linear and terminates by construction. It does mean the command list must be applied in document
order and undone in reverse, which is exactly what `MacroCommand` guarantees.

I chose to clear the redo stack on any new edit rather than build an undo tree. Linear undo is what
users have internalised, and a branching history needs UI to be usable at all. The information is
not lost cheaply though - the discarded branch's commands are still valid objects, so keeping them
as a tree is a data-structure change in `UndoStack` and nothing else. That is the shape of a good
answer to the follow-up: the seam already exists.

## Concurrency and failure modes

This is single-threaded and there are no locks, on purpose. A text buffer with two concurrent
writers is not a locking problem, it is a merge problem: two users typing at overlapping offsets
need operational transformation or a CRDT, because the second edit's offsets are stale by the time
it applies. Wrapping the piece table in a mutex produces a buffer that is thread-safe and still
loses data. If the requirement were collaboration I would say so and change the model - every edit
carries a version, the server transforms incoming edits against concurrent ones, and the piece
table becomes the local materialisation.

The failure modes that do exist are about offset validity. `_check` rejects any range outside the
document, and the demo shows a delete past the end raising `PositionError` instead of silently
truncating. The subtler one is a stale command: an `InsertText` built for offset 9 and applied
after the document has changed inserts at the wrong place, and nothing detects it. Real editors
guard this with a document version stamped into each command. The undo stack is safe from this
because commands are applied and reversed in strict LIFO order against the same document, but any
feature that defers or reorders commands - a background formatter, a macro replay - needs the
version check.

Memory is the piece table's honest weakness. The add buffer is append-only and never compacted, so
a session that types and deletes the same paragraph a thousand times keeps every version. Editors
solve this by rewriting the buffer on save, which is also when the piece list gets collapsed back
to one span. Similarly, the undo stack is capped at 500 entries here, which means the oldest edits
become unreachable - and that cap is what stops a long session from holding the entire edit history
in memory.

## Expectations by level

Target level: **Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Undo granularity. Typing over a selection is a delete *and* an insert, and one
> Ctrl-Z must reverse both — a design that pushes them separately hands the user back their deleted
> text with the typed characters still in place, and it looks fine in every single-edit demo. The
> same trap at scale is replace-all: it must be one undo entry, its children must be undone in
> **reverse** order (forward order applies at offsets the later edits already shifted), and
> `replace_all("a", "aa")` must terminate rather than replacing its own output forever.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- Insert, delete, caret movement and a working undo of the last edit.
- The buffer is a named structure with its own invariants, and a selection is an anchor-and-head object rather than two loose integers the caller keeps in order.

### Senior — expected
- Edits are position-independent: inserting in the middle of a large document does not copy the document.
- Every mutation goes through the history, so "undoable" is structural rather than something each new feature has to remember.
- Undo restores the caret as well as the text, and a new edit after an undo discards the redo branch.
- A composite command makes multi-edit operations one user-visible action, and undoes its children in reverse.

### Staff — differentiators
- Justifies the buffer choice against the alternatives on the axis that matters — piece table for immutability and free undo bytes, gap buffer for cursor-local typing, rope for large files with scattered edits — rather than asserting one is best.
- Names the piece list's own decay: it fragments as editing proceeds, coalescing consecutive keystrokes hides it, and the real fix is a balanced tree keyed by cumulative length.
- Says out loud that concurrent editing is not this design with a lock on it, and that the add buffer is never compacted, so a long session retains every version of every deleted paragraph.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×3 | | |
| 2 | Correctness under edge cases | ×3 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×3 | | |
| 5 | Extensibility | ×2 | | |
| 6 | API hygiene | ×2 | | |
| 7 | Testability | ×1 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Storing the document as an immutable string and calling `s[:i] + new + s[i:]`. Every keystroke is
O(n) and a copy, and the design question has been answered wrong in one line.

Picking a data structure without saying what it optimises for. The interviewer is not testing
whether you memorised "piece table"; they are testing whether you can say that insertion cost,
undo cost and read cost pull in different directions.

Implementing undo by snapshotting the whole document. It works, it is O(n) memory per keystroke,
and it makes the Command pattern pointless. Store the delta.

Forgetting to restore the caret on undo. Textually correct, and it feels broken.

Undoing a macro's children in forward order. The offsets recorded by later commands assume earlier
commands have been applied, so reversing them out of order corrupts the document - and the bug only
shows when the replacements have different lengths.

Recomputing the next match after each replacement in replace-all. Quadratic at best, and an
infinite loop when the replacement contains the needle.

Not clearing redo on a new edit, which lets the user redo into a history that no longer exists.

Treating the selection as a start/end pair rather than anchor/head. Then shift-clicking backwards
from the anchor either fails or silently flips, and the caret ends up on the wrong side.

Letting a delete of length zero, or a range that starts at the document end, fall into the general
path. Both are common and both hit boundary conditions in `_split_at`.

## Follow-up questions

1. **How do you map an offset to a line and column?** Keep a sorted array of line-start offsets
   alongside the piece table and binary search it. The hard part is maintaining it under edits:
   an insert shifts every start after it, so real editors store line counts per piece and walk
   the piece tree, which is the strongest argument for making the piece list a tree.
2. **How would you group keystrokes into one undo step?** Coalesce at the command level, not the
   buffer level: if the new `InsertText` is adjacent to the top of the undo stack and less than a
   second has passed, merge them. Break the group on a cursor move, on a delete, or on whitespace.
3. **What breaks when the file is a gigabyte?** `text()` does. Memory-map the original, read
   through pieces lazily, and never materialise the whole document; the piece table is chosen
   partly because it can do this and a gap buffer cannot.
4. **How would you add regular-expression search?** A third `SearchStrategy`. The interesting part
   is that a regex can match across piece boundaries, so searching the piece list directly needs a
   streaming matcher - which is why the NFA simulation from the regex problem, being incremental,
   is the right engine.
5. **How would you support multiple cursors?** A list of `Selection`s, and every editing operation
   becomes a `MacroCommand` over them - applied in descending offset order so earlier edits do not
   shift later ones, or in ascending order with a running shift, exactly as replace-all does.
6. **How would you make undo branching rather than linear?** `UndoStack` becomes a tree with a
   current node; undo moves to the parent, redo picks a child, and a new edit adds a sibling
   instead of clearing. The commands themselves do not change at all.
7. **How would you turn this into a collaborative editor?** Give each edit a site id and a version
   vector, transform incoming remote edits against local ones that the sender had not seen, and
   apply the result. The piece table stays as the local materialisation; the command becomes the
   wire format.
8. **When does the piece list need compaction?** When the piece count grows large enough that the
   O(p) walks dominate - typically after tens of thousands of scattered edits. Compact on save, or
   when p exceeds a multiple of the last compaction, and reset the undo stack or rebase it.

## Complexity

`insert` is O(p) to locate the split point plus O(1) for the splice, and O(1) amortised when
coalescing applies, which is the common typing case. `delete` is O(p) for the two splits plus O(p)
to rebuild the kept list, plus the O(n) `substring` call it makes to capture the removed text for
undo - that is the one place the current implementation is worse than it needs to be, and reading
through pieces directly would make it O(p + removed length).

`text()` is O(n) in document length and allocates. `substring` inherits that, so search is O(n) per
call, and `replace_all` is O(n + k) for k matches on top of one `text()` build. With a piece tree
and piece-wise reading, location becomes O(log p) and search becomes O(n) with no allocation.

Undo and redo are O(1) stack operations plus the cost of the command's own `execute`/`undo`, so an
insert undo is one delete. A `MacroCommand` costs the sum of its children. Space is O(original +
total inserted text) for the buffers - deleted text is retained - plus O(p) for the piece list and
O(undo limit) for the history.

## Run it

```bash
python3 problems/text-editor/solution.py
```

The demo opens a one-piece document, types in the middle to show the piece split, types three more
characters to show coalescing keep the piece count flat, replaces a selection and asserts it landed
on the undo stack as a single action, finds a needle by wrapping past the end of the document, swaps
in the case-insensitive search strategy, runs a three-hit replace-all and undoes all three with one
Ctrl-Z, undoes past the beginning to get `None` rather than a crash, shows a new edit discarding the
redo branch, and finishes with an out-of-range delete raising `PositionError`.
