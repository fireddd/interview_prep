# Document Builder

> Assemble a structured document - sections, paragraphs, tables, images - through a fluent builder,
> then render the same tree as Markdown, HTML or plain text without the nodes knowing any of them.

**Archetype:** Parser / Framework · **Source:** [Cracking Walnuts](https://crackingwalnuts.com/low-level-design/document-builder)

## Problem

A reporting service needs to emit the same content three ways: Markdown for the internal wiki,
HTML for the web dashboard, and plain text for the email digest that goes to people whose clients
strip markup. The content is structured - nested sections, tables with per-column alignment,
images with captions - and it is assembled programmatically from query results, not typed by a
human. Add a fourth format next quarter, probably PDF, and add a table-of-contents feature that is
not a format at all.

Two separable concerns fall out immediately. The first is construction: building a nested tree
through a constructor call with twelve arguments is unusable, and building it by mutating a
half-formed object leaves every consumer wondering whether the document is finished. A builder
with a fluent interface and an explicit section stack lets nesting be expressed in a flat call
chain, validates each step as it happens, and hands back an immutable-in-spirit tree only once
everything balances.

The second is rendering, and it is where the design earns its keep. If each node knows how to
render itself, adding a format means editing every node class - six classes touched to add PDF, and
the node classes accumulate formatting knowledge they should not have. Visitor inverts that: nodes
expose `accept`, each output format is one class implementing one method per node type, and the
node classes never change again. The cost is the mirror-image rigidity - adding a node type means
adding a method to every visitor - and knowing which of those two axes is more likely to move is
exactly the judgement being tested. Here formats change often and node types rarely, so Visitor is
the right way round.

The tell that the abstraction is real is a visitor that is not a renderer at all. `OutlineVisitor`
walks the same tree to produce a table of contents and a word count, and it required no change to
any node. If a candidate's design cannot absorb that, the separation was cosmetic.

## Requirements

### Functional

1. Build a document with a title and author, containing paragraphs, bullet lists, tables and
   images in any order.
2. Sections nest to arbitrary depth, with heading level derived from nesting rather than passed in
   by the caller.
3. The builder is fluent - every method returns something chainable - and a table has its own
   nested builder that returns control to the parent.
4. Validate as you build: a row whose cell count does not match the header count, an empty bullet
   list, an alignment list of the wrong length, and closing a section that was never opened all
   fail immediately with a specific error.
5. `build()` refuses a document with unclosed sections or no content, and names the sections that
   are still open.
6. Render the same tree to Markdown, HTML and plain text; each format applies its own escaping,
   nesting and alignment rules.
7. Tables carry per-column alignment which every renderer honours in its own idiom.
8. Support at least one non-rendering traversal - a table of contents and a word count - proving
   the visitor interface is general.

### Non-functional

Adding a format must touch no existing class. Rendering is a pure function of the tree, so the
same document renders identically every time and is trivially cacheable. Escaping is the
renderer's responsibility and must not leak into the content: a paragraph containing `<fleet>`
stores those characters literally and only the HTML renderer escapes them. The tree is built once
and read many times, so there is no shared mutable state and no locking.

### Out of scope

Inline formatting - bold, italic, links inside a paragraph - which would need a run-level tree
inside `Paragraph` and roughly doubles the node count. Also out: page layout, pagination and
widow/orphan control, real PDF or DOCX byte generation, templates and variable substitution,
styling and themes, footnotes and cross-references, and parsing a document back out of any of the
rendered formats.

## Core abstractions

| Class | Responsibility |
| --- | --- |
| `Node` | Abstract element; `accept` for visitors, `children`/`walk` for traversal |
| `Paragraph` | Leaf: a block of prose |
| `BulletList` | Leaf: an ordered collection of item strings |
| `Table` | Leaf: headers, rows, per-column `Align`, optional caption, column widths |
| `Image` | Leaf: source, alt text and caption |
| `Align` | Enum of column alignments |
| `Section` | Composite: heading, level, and an ordered list of child nodes |
| `Document` | Root composite: title, author, blocks, plus `render` |
| `Visitor` | Abstract one-method-per-node-type interface, with `render_all` for children |
| `MarkdownRenderer` | Emits GitHub-flavoured Markdown including alignment markers |
| `HtmlRenderer` | Emits semantic HTML with escaping |
| `PlainTextRenderer` | Emits indented, underlined, column-aligned text with no markup |
| `OutlineVisitor` | Non-rendering traversal: table of contents and word count |
| `TableBuilder` | Nested builder validating row width, returning to the parent |
| `DocumentBuilder` | Fluent assembly with a section stack and build-time validation |
| `DocumentBuildError` | Raised for every invalid builder state |

## Client contract

Everything a caller may rely on, and nothing else. This boundary is fixed across SDE-1, Senior
and Staff attempts — what changes is what you build behind it.

### `DocumentBuilder(title, author='unknown')`
A single-owner object. Its state is a position in a call sequence, so sharing one across threads
has no coherent meaning — do not.

### `section(heading)` / `end_section()`
- **Guarantees** the heading level is derived from nesting depth, not passed in. The caller cannot
  produce an `h4` directly under the title, and moving a subtree in the source moves its heading
  levels with it.
- **Guarantees** placement is decided by the call sequence with **no lookahead**: content lands in
  the most recently opened, not-yet-closed section, full stop. Closing is explicit precisely so
  that a forgotten close is an error rather than a block that quietly ends up one level too deep —
  a document that looks right in Markdown and wrong in HTML.
- **Raises** `DocumentBuildError` from `end_section` when nothing is open.

### `paragraph(text)` / `bullets(*items)` / `image(src, alt, caption='')`
Each appends to the current section and returns the builder, so the chain never breaks.
- **Guarantees content is stored verbatim and never pre-escaped.** A paragraph containing
  `<fleet>` holds those characters literally; it reaches plain text unchanged and HTML as
  `&lt;fleet&gt;`. Escaping is a rendering decision and this is the promise that makes rendering the
  same tree three ways possible at all.
- `paragraph` strips surrounding whitespace. `bullets` **raises** `DocumentBuildError` on an empty
  list — an empty bullet list is a bug at the call site, not an empty rendering.

### `table(*headers) -> TableBuilder` … `end_table() -> DocumentBuilder`
A nested builder with its own invariants that hands the parent back, so the chain survives.
- **Guarantees** each row is validated **as it arrives**: a mismatched cell count or alignment
  count fails at the `row()` or `align()` call, pointing at the line that is wrong rather than at
  the end of a fifty-call chain.
- **Weak guarantee, stated plainly:** the table joins the document only on `end_table()`. A chain
  that opens a table and never closes it **silently drops it** — nothing raises, and `build()`
  succeeds with the table missing. Unlike a forgotten `end_section`, this one is not caught.

### `build() -> Document`
The only global validation point, because unclosed structure cannot be detected until the caller
says they are finished.
- **Raises** `DocumentBuildError` naming **which** sections are still open, and separately for a
  document with no content.
- **Not a snapshot and not a copy.** It returns the live tree the builder has been appending to,
  and the builder remains usable afterwards — appending again mutates a document already handed
  out. A failed `build` is also recoverable: close the sections and call it again.
- **The returned tree is mutable.** `Document.blocks` is a plain list; nothing stops a caller
  mutating it and invalidating a cached render or the levels assigned during construction.

### `document.render(visitor) -> str`
- **Guarantees rendering is a pure function of the tree.** The same document renders identically
  every time and is trivially cacheable, and any number of threads may render the same document
  concurrently.
- **Caller must use a fresh visitor per render.** Visitors are permitted to accumulate state — the
  outline traversal collects headings and a word count — so reusing one instance across two renders
  doubles its results, and sharing one across threads interleaves them. The interface does not
  distinguish stateful visitors from stateless ones, which is a gap, not a subtlety.

### Implementing a `Visitor`
- **Caller must** supply one method per node type. This is the deliberate direction of the
  trade: adding a format is one new class and touches nothing existing; adding a *node type* means
  editing every visitor. That is the right way round only while formats change more often than node
  types do — which is the assumption this contract is built on.
- **Guarantees** a visitor is not required to be a renderer. Returning empty strings and
  accumulating state is a supported use, which is how a table of contents and a word count are
  built without touching a node class.

## Design evolution

Start naive and let each version break under real pressure. Every pattern below arrives because
something forced it, which is the only honest reason to add one.

### V1 — append markup to a string

`out += f"## {heading}\n\n"`, `out += "- " + item`. One function per report, Markdown straight out,
and for a single destination it is hard to beat.

**What breaks.** The same report has to go on the wiki as HTML. The structure now exists only as
characters — `##` does not tell you the heading is level two, and a paragraph reading
`Compute spend fell 12% after the <fleet> resize` must survive as-is in text and become
`&lt;fleet&gt;` in HTML. Once you have a string you can no longer tell content from markup.

### V2 — a node tree with a method per format

`Paragraph`, `BulletList`, `Table`, `Section`, `Image`, each with `to_markdown`, `to_html`,
`to_text`. Structure is real: `Section.level` is a number, and escaping happens in `to_html` only.

**What breaks.** Six node classes times every new format. Worse, the table of contents is not a
format — it walks the tree collecting `(level, heading)` and counting words, returning no markup at
all — and there is no `to_x` shaped hole for it.

### V3 — the traversal moves out of the nodes

`Node.accept(visitor)` and one `visit_*` method per type. `MarkdownRenderer`, `HtmlRenderer` and
`PlainTextRenderer` are one class each and touch no node; `OutlineVisitor` returns empty strings and
accumulates instead, which is the proof that the seam was cut in the right place.

**What breaks.** Construction. Assembling the tree by hand means passing `Section("Incidents", 2)`
with the depth counted by the caller, and a table row with two cells under three headers is not
caught until a renderer zips them and quietly drops a column.

### V4 — a builder that validates while you type

`DocumentBuilder` keeps a section stack, so nesting depth is derived rather than declared;
`TableBuilder` rejects a mismatched row at the call that made it; `build()` refuses unclosed
sections and empty documents.

**What it costs.** The fluent chain reads like data but is a stack machine — `end_section` and
`end_table` are the caller's duty, and a forgotten one surfaces at `build()` rather than at the
offending line. Visitor's bill comes due too: a new node type is a new abstract method and an edit
to all four visitors. That is the right way round only while formats change more often than the
node vocabulary, which here they do.

## Design patterns

**Builder** is `DocumentBuilder`, and the reason it exists is the section stack. Without it,
nesting has to be expressed either by passing constructed subtrees as arguments - which loses the
flat chain that makes the call site readable - or by the caller tracking depth. `section()` pushes,
`end_section()` pops, and `_append` always targets the top of the stack, so where a paragraph lands
is decided by the structure of the call sequence. `TableBuilder` is the same idea one level down: a
sub-builder with its own invariants that hands the parent back on `end_table()`, which is what
keeps the chain unbroken.

**Composite** is `Section` and `Document` holding `Node`s. A section containing a section
containing a table needs no special case in any renderer, because `render_all` treats children
uniformly. `Section.level`, assigned by the builder from the stack depth, is the one piece of
positional information the tree carries, and it is there so renderers do not have to maintain a
depth counter across a traversal they do not control.

**Visitor** is the rendering layer. `Node.accept` double-dispatches to the right `visit_*` method,
so each renderer is a single cohesive class holding all of one format's rules - escaping, nesting,
alignment - rather than having those rules scattered across six node classes. `OutlineVisitor` is
the proof that the interface is not renderer-shaped: it returns empty strings from most methods and
accumulates state instead, and it needed no change anywhere else.

**Template Method** in miniature is `Visitor.render_all`, which fixes how a list of children is
joined and lets subclasses vary the separator. Markdown wants blank lines between blocks and HTML
wants single newlines; that is one argument rather than two copies of a loop.

## Key decisions and trade-offs

I chose Visitor over polymorphic `render()` methods on nodes. The deciding question is which axis
changes faster. Formats change often - PDF this quarter, Confluence storage format next - and node
types change rarely, so I want adding a format to be one new class and adding a node type to be the
expensive operation. Visitor gives exactly that shape. If the situation were reversed - a plugin
system where third parties contribute node types but everyone renders to HTML - I would flip to
`render()` on the node, because then the expensive operation would be the one that never happens.
The trade-off is real either way and stating it is the point.

I chose to derive `Section.level` from builder stack depth rather than have renderers count depth
during traversal. Renderers do not control the traversal - `render_all` recurses through
`accept` - so a depth counter would have to be visitor state incremented and decremented around
each recursion, which is stateful in a way that breaks if a visitor is reused or if a subtree is
rendered on its own. Storing the level on the node makes a subtree independently renderable, which
is what a partial re-render or a fragment cache needs. The cost is that moving a section in the
tree requires renumbering its descendants.

I chose builder-time validation over a separate validate step on the finished document. Catching a
row with the wrong cell count at the `row()` call points at the exact line that is wrong; catching
it at `build()` points at the end of a fifty-call chain. The exception is the structural check -
unclosed sections - which cannot be detected until the caller says they are done, so `build()`
raises and names them. That split is deliberate: local errors are local, global errors are global.

I chose to make `end_section()` explicit rather than auto-closing on the next same-or-shallower
`section()` call. Auto-closing gives a shorter call chain and makes "which section does this
paragraph belong to" depend on lookahead, which is the sort of thing that produces a document that
looks right in Markdown and wrong in HTML. Requiring the close makes the nesting visible in the
source and makes a forgotten close an error rather than a silently misplaced block. If the API were
for humans writing documents by hand rather than for code generating them, I would reconsider.

I chose to keep escaping entirely inside renderers rather than storing pre-escaped content. Content
that is escaped at construction time is wrong for every format except the one it was escaped for,
and the bug - double-escaped ampersands in the email digest - is the classic symptom. The demo
asserts both directions: `<fleet>` survives into plain text unchanged and appears as `&lt;fleet&gt;`
in HTML. The corollary is that a renderer that forgets to escape is a security bug, so escaping
belongs in one helper per renderer, not sprinkled per method.

## Concurrency and failure modes

Nothing here is shared across threads, and that is a property of the shape rather than an
omission. A `DocumentBuilder` is a single-owner object with mutable state - the section stack -
and sharing one across threads has no coherent meaning, because the stack encodes a position in a
call sequence. Once `build()` returns, the tree is only read, so any number of threads can render
the same document concurrently as long as they use separate visitor instances. That last clause
matters: `OutlineVisitor` and `PlainTextRenderer` both hold state (`entries`, `words`, `width`), so
sharing a visitor across threads would interleave results. Stateless renderers could be shared
safely, and the interface does not distinguish them, which is a gap a real library would close by
documenting visitors as single-use.

The failure modes are mostly builder misuse, and each has a specific error: mismatched row width,
mismatched alignment count, empty bullet list, `end_section` under-flow, unclosed sections at
build, and an empty document. What is deliberately not checked is content validity - an image
source that does not exist, a table with a hundred columns that no renderer can lay out, a
paragraph containing a raw newline that Markdown will interpret. Those are renderer-specific and
would be caught by a per-renderer lint pass, which is naturally another visitor.

The one structural hazard is that the tree is mutable after `build()` - `Document.blocks` is a
plain list. Nothing stops a caller mutating it and invalidating cached renders or the levels
assigned during construction. Freezing the tree at build time, by converting the lists to tuples
and the dataclasses to frozen ones, would close it at the cost of making the builder do a full copy;
for a document assembled once and rendered many times that is a trade I would take in production.

## Expectations by level

Target level: **SDE-1 / Senior**. Definitions and bands in [docs/grading.md](../../docs/grading.md).

> **The hard case.** Escaping, and where it lives. A paragraph containing `<fleet>` must reach
> plain text as `<fleet>` and HTML as `&lt;fleet&gt;` — which is only possible if nothing is escaped
> at construction time. Store it escaped for one format and it is wrong for every other, and the
> symptom is the double-escaped ampersand in the email digest that nobody notices for a month. The
> structural companion is unbalanced nesting: a forgotten `end_section` must fail and name the open
> sections, because the alternative is a block that silently lands one level too deep and looks
> right in Markdown while being wrong in HTML.
>
> This is what dimension 2 scores against. Decide how you'll handle it *before* reading the
> solution — that decision is also your dimension-8 evidence.

### SDE-1 — baseline
- A nested document is assembled through a chain that reads top to bottom, and renders to more than one format.
- Sections, tables and images are node classes with an enum for alignment — not nested dicts with a `"type"` string key.

### Senior — expected
- Rendering lives in one class per format, so adding PDF touches no node class and no existing renderer.
- Heading level comes from nesting depth rather than from the caller, which makes a subtree independently renderable.
- Local errors fail locally — a wrong-width row fails at `row()` — while structural errors fail at `build()`, and the two are separated on purpose.
- Content is stored raw and escaped only at render time, with escaping in one helper per renderer rather than sprinkled across its methods.

### Staff — differentiators
- Names the axis explicitly: Visitor is right because formats change faster than node types, and says which way they would flip the design if third parties contributed node types instead.
- Notices the tree stays mutable after `build()` and prices the fix — freezing costs a full copy, worth it for a document rendered many times.
- Spots that stateful visitors are indistinguishable from stateless ones in the interface, so reuse silently doubles an outline's results, and proposes documenting or enforcing single-use.

## Self-review rubric

Score each dimension 0–2 per [docs/grading.md](../../docs/grading.md), multiply by weight,
total out of 36. Weights are tuned for this problem.

| # | Dimension | Weight | Your score (0–2) | Weighted |
|---|---|---|---|---|
| 1 | Domain modelling | ×2 | | |
| 2 | Correctness under edge cases | ×2 | | |
| 3 | Concurrency / atomicity | ×1 | | |
| 4 | Complexity | ×1 | | |
| 5 | Extensibility | ×3 | | |
| 6 | API hygiene | ×3 | | |
| 7 | Testability | ×3 | | |
| 8 | Judgment | ×3 | | |
| | **Total** | **/36** | | |

Score before reading `solution.py`, then re-score. A ~6 point gap is normal; 15 means you
graded your intentions.

## Common mistakes

Putting `to_markdown()` on every node. It works, and adding PDF means opening six files and
reviewing six diffs, and the node classes end up knowing about escaping rules for four formats.

Escaping at construction time. Then plain text shows `&lt;fleet&gt;` and HTML shows
`&amp;lt;fleet&amp;gt;`, and the fix has to be applied in every producer instead of one renderer.

Letting the builder return a half-built document. If `build()` can be called with a section still
open and returns something, every downstream consumer inherits the ambiguity.

Passing heading level as an argument to `section()`. The caller then has to track depth, and a
document with a level-4 heading directly inside a level-1 section is silently accepted.

Forgetting that the table is a nested builder and letting `row()` return the document builder. The
chain then type-checks but `row()` can be called on a document with no open table.

Building the table of contents by string-scanning the rendered Markdown for lines starting with
`#`. It works and it breaks on a code block containing a comment, and it is the exact thing the
tree was built to avoid.

Making `Visitor` methods take `Node` instead of the concrete type. Then every method starts with an
isinstance chain and the double dispatch has bought nothing.

Rendering children by recursing manually in each visit method rather than through a shared helper.
It is fine until the separator rules differ between formats and one of the six methods is missed.

## Follow-up questions

1. **How would you add a PDF renderer?** One new `Visitor` subclass. The interesting part is that
   PDF needs measurement and pagination, so it would build an intermediate layout tree rather than
   emit bytes directly - which is a second visitor over the first visitor's output, not a change to
   the document model.
2. **How would you add inline formatting - bold, links - inside a paragraph?** `Paragraph.text`
   becomes a list of runs, each a `Node`, and the visitor grows `visit_run` methods. That is the
   expensive direction for Visitor and it is worth saying so: six visitors each need new methods.
3. **How would you support a table of contents that appears at the top of the rendered output?**
   Two passes: run `OutlineVisitor` first, insert the result as a node at the front, then render.
   This is why the outline is a visitor rather than a renderer feature.
4. **How would you cache rendering for a large document?** Memoise per node and per renderer,
   keyed by node identity and a content version. It works because rendering is pure and because
   `Section.level` makes a subtree independently renderable.
5. **What if two renderers need mostly the same logic - Markdown and Confluence, say?** Subclass
   the renderer and override the four methods that differ. Visitor composes with inheritance
   fine; the risk is a base class that grows hooks for every variant, at which point separate
   classes with a shared helper module is cleaner.
6. **How do you stop a renderer forgetting to escape?** Make the unescaped path harder to reach:
   a `Text` wrapper type that only the escape helper can produce, so a raw string cannot be
   concatenated into output. In Python that is a convention; in a typed language it is enforceable.
7. **How would you validate a document against a schema - say, every report must have a Summary
   section?** Another visitor that collects headings and asserts on them, run as part of `build()`
   or as a separate lint step. Not a change to any node.
8. **Should the tree be immutable?** Yes, after `build()`. Convert lists to tuples and the
   dataclasses to `frozen=True`, so caching and concurrent rendering are safe by construction. The
   builder already has the only mutable phase, which makes this a small change.

## Complexity

Building is O(1) per call: `section`, `paragraph`, `bullets`, `image` and `row` each append to a
list, and the section stack makes finding the insertion point O(1) rather than a tree search.
`build()` is O(1) plus the size of the open-section list it reports on failure.

Rendering is O(n) node visits, and each visit is O(size of that node's content) for the string it
produces, so a full render is O(total content). The one exception is `Table.column_widths`, which
is O(rows * columns) and is recomputed per render; caching it on the table would matter only for
very large tables. String assembly uses `join` rather than repeated concatenation, so a document
with d blocks costs O(total length) rather than O(total length * d).

`walk()` is O(n) and lazy. Space is O(n) for the tree, plus O(total rendered length) for the output
string, plus O(depth) stack for the recursive traversal - which is the one place a pathologically
nested document would fail, at Python's recursion limit rather than at memory.

## Run it

```bash
python3 problems/document-builder/solution.py
```

The demo builds one quarterly report - nested sections, a bullet list, an aligned table with a
caption, and a captioned image - then renders it three ways from the same tree, showing the
Markdown table with its right-alignment marker, the plain-text underlined headings, and the HTML
where `<fleet>` becomes `&lt;fleet&gt;` while plain text leaves it alone. It then runs a visitor
that is not a renderer to produce a table of contents and a word count, and finishes by driving the
builder into five invalid states - bad row width, unopened section, empty list, empty document, and
unclosed sections - each rejected with a specific message.
