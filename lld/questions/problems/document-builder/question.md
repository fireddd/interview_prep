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

---

*Attempt this before reading anything else.* When you are done, open
[`README.md`](README.md) for the level expectations, the self-review rubric, the design
walkthrough and the reference implementation — and run it with:

```bash
python3 solution.py
```
