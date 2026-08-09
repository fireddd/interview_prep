# Extensions — Document Builder

Three extensions on top of [`solution.py`](solution.py), escalating in seniority. Each is a
question first: attempt it before opening the matching `extension_*.py`.

Two things stay true throughout, and every extension leans on them. **Escaping happens at render
time** — the tree holds the author's literal `<`, and each renderer decides for itself what to do
with it. And **the tree is the only shared truth** — anything a format cannot say is lost the
moment it is rendered.

## Extension 1 — A Slack renderer, and an audit that renders nothing *(SDE-1)*

**Ask.** Publish the report to Slack. Slack mrkdwn has no heading syntax and no table syntax, and
its escaping rule looks like HTML's until you notice it is contextual. Then add a second `Visitor`
that produces no document at all: an accessibility audit reporting images with no alt text and
tables with no caption.

**Requirements.**
1. Prose escapes `&`, `<`, `>`; the URL inside Slack's `<src|label>` link syntax must be left raw,
   or the link stops resolving. Same renderer, two rules.
2. Tables get fixed-width columns inside a code fence — by delegating to `PlainTextRenderer`, not
   by reimplementing alignment.
3. Neither class costs the core file anything: no node, no builder, no existing renderer changes.

**Contract delta.** None. Both plug into the existing `Visitor` seam, so
`document.render(SlackRenderer())` works on every tree the builder already produces.

**Why this tier.** This is the seam working exactly as advertised — "adding a format is one class
and touches no node" — and the point of doing it is what you notice on the way. Slack has one
weight of bold, so a level-1 and a level-3 section render *identically*: `Section.level` has
nowhere to go, and the renderer drops it without a word. The delegated table quietly drops the
caption for the same reason. Extension 1 is about noticing that; extension 3 is about deciding
whether "quietly" is acceptable.

Solution: [`extension_1_slack_renderer.py`](extension_1_slack_renderer.py)

## Extension 2 — Cross-references and a table of contents *(Senior)*

**Ask.** Let a document talk about itself. `.section("Incidents", label="incidents")` names a
section; `ref("incidents")` embeds a placeholder in any paragraph or bullet, and resolves to
`§1.1 "Incidents"`. Prepend a table of contents.

**Requirements.**
1. A reference may point **forward**, to a section that does not exist yet when the call is made.
2. An unknown label fails at build; a placeholder must never reach the output.
3. The table of contents must not change the numbers the references resolved against.
4. While you are in there: catch the abandoned `TableBuilder`.

**Contract delta.** `build()` gets stricter and does more. It now raises for an unknown reference
label and for a table that never got `end_table()`, and the returned `Document` carries two extra
front-matter blocks. `section()` takes an optional `label=`. A document that uses no labels renders
exactly as it did before.

**Why this tier.** The forward reference is what forces the shape. Nothing can be resolved while
the fluent chain is still running, so resolution has to wait for a closed tree — `build()` grows a
second pass, and the second pass becomes the place where every deferred question is answered at
once: numbering, substitution, contents, and the table nobody ended. That last one is the README's
own sharp edge: `.table(...).row(...)` without `.end_table()` drops the table with *no error at
all*, because a `TableBuilder` only reaches the tree when `end_table` hands it back. A builder that
already tracks unfinished business at build time is the honest place to catch it.

The trap is the contents block. Section numbers are positional, so inserting the contents as a
`Section` would make it §1 and put every reference off by one — the document would misdocument
itself. It goes in as front matter (a `Paragraph` and a `BulletList` at document level), unnumbered
by construction, and the demo asserts the numbering is byte-identical with the contents switched
off. Escaping stays render-time and free: the substitution lands in `Paragraph.text`, so a heading
containing `<fleet>` is escaped by HTML and left alone by plain text without anyone arranging it.

Solution: [`extension_2_cross_references.py`](extension_2_cross_references.py)

## Extension 3 — What is guaranteed to survive the format? *(Staff)*

**Ask.** Render one document to two targets and state, precisely and executably, what the builder
guarantees is the same in both — and what is explicitly the renderer's business.

**Requirements.**
1. Name the core the builder guarantees, and check it against real output.
2. Name what is renderer-specific, including things that are *not* markup.
3. Make an undeclared loss a detectable bug, in both directions.

**The tension.** Render `build_report()` to plain text and the table's caption — "Downtime by
incident", typed through the public `TableBuilder.caption` — is gone. `PlainTextRenderer.visit_table`
never reads the field. No error, no warning, nothing in the docstring. The builder accepted content
that a renderer cannot express, and it cannot know which renderer, because the renderer set is open
*by design* — that openness is the entire reason Visitor is here.

Three answers exist. Reject at build time: couples the builder to a set of renderers it must not
know about, and dies the moment someone writes a renderer in their own module. Drop silently: the
status quo, where a `.caption(...)` call's effect depends on an argument passed somewhere else
entirely. Or split the contract in two — a **core** every renderer must reproduce, and an
**enhancement** layer each renderer declares in advance, where a loss is legal and an *undeclared*
loss is a bug.

The third is the only one that scales, and the reason is worth saying out loud: patching
`PlainTextRenderer` to print captions would fix this instance and leave the class of problem
untouched. Slack genuinely has no headings, and no amount of care in `visit_section` will invent
them. The contract has to survive a target that *cannot* comply.

So: **guaranteed identical** is the content stream — title, author, every heading, paragraph,
bullet, table header and cell, and every image's alt text, all present and in document order.
"Identical" cannot mean byte-identical, because escaping is render-time; the comparison runs
*through the renderer's own escape function*, which is why `escape` becomes part of a declared
profile instead of a private helper. **Explicitly renderer-specific** is markup, layout, the
declared enhancement losses — and, less obviously, ordering *within* a block: HTML emits
`<caption>` before the headers, Markdown puts it after the whole table, so captions are checked for
presence and never for position.

Profiles are checked rather than believed, which needs two different instruments. A renderer that
over-claims `TABLE_CAPTION` is caught by looking for the string. A renderer that over-claims
`HEADING_DEPTH` is not — no string is missing from Slack's output, the two depths simply render the
same — so that one is caught by a probe that renders one heading at two depths and compares the
lines. Under-claiming is not a violation but is still reported: a stale profile is still wrong.
`strict_render(doc, renderer, require={...})` is the payoff for the client, who now gets a
`FidelityError` instead of a quietly poorer document.

Solution: [`extension_3_render_fidelity.py`](extension_3_render_fidelity.py)
