"""Extension 2 (Senior) — Cross-references and a table of contents, resolved in a second pass.

A document that can talk about itself: `.section("Incidents", label="incidents")` names a section,
and `ref("incidents")` embeds a placeholder anywhere a paragraph or bullet accepts text. At
`build()` the placeholders become `§2.1 "Incidents"`, and a table of contents is prepended.

The whole difficulty is that **a reference can point forward**. `See §? for details.` is written
into the tree before the section it names exists, so nothing can be resolved while the fluent chain
is still running. Resolution has to wait until the tree is closed — which means `build()` grows a
second pass, and the second pass is where every deferred question gets answered at once:

1. Number the sections (`Section.level` already carries the depth; a running counter per level
   turns that into `2.1`).
2. Substitute every `[[ref:label]]` token. An unknown label is a `DocumentBuildError`, not a
   placeholder leaking into the output.
3. Prepend the table of contents.
4. Notice the `TableBuilder` that was never ended. The README calls this out as a real sharp edge:
   `.table(...).row(...)` without `.end_table()` drops the table with no error at all, because a
   `TableBuilder` only reaches the tree when `end_table` hands it back. A builder that already
   tracks unfinished business at build time is the right place to catch it.

**The invariant the table of contents nearly breaks.** Section numbers are positional. If the
contents were inserted as a `Section`, it would become §1 and every reference resolved in step 2
would be off by one — the document would document itself incorrectly. So the contents go in as
front matter (a `Paragraph` plus a `BulletList` at document level), which is *unnumbered by
construction*. Numbering runs before insertion and is unaffected by it; the assertions below pin
that down.

Escaping is still render-time and still nobody's business but the renderer's: a reference to a
section whose heading contains `<fleet>` substitutes a literal `<` into the paragraph text, and
HTML escapes it while plain text does not — for free, because the substitution lands in the tree
rather than in rendered output.

Client contract delta: `build()` gets stricter and does more. It now also raises for an unknown
reference label and for an unended table, and the returned `Document` has two extra front-matter
blocks it did not have before. `section()` takes an optional `label=`. Everything else is
unchanged, and a document that uses no labels renders exactly as before.

    python3 problems/document-builder/extension_2_cross_references.py
"""

from __future__ import annotations

import re
from typing import Sequence

from solution import (
    Align,
    BulletList,
    Document,
    DocumentBuilder,
    DocumentBuildError,
    HtmlRenderer,
    MarkdownRenderer,
    Node,
    Paragraph,
    PlainTextRenderer,
    Section,
    TableBuilder,
)

_TOKEN = re.compile(r"\[\[ref:([A-Za-z0-9_-]+)\]\]")


def ref(label: str) -> str:
    """A placeholder for a section that may not exist yet. Resolved at build time."""
    return f"[[ref:{label}]]"


class _TrackedTableBuilder(TableBuilder):
    """A TableBuilder that tells its parent when it is finished -- and when it never is."""

    def __init__(self, parent: ReferencingBuilder, headers: Sequence[str]) -> None:
        super().__init__(parent, headers)
        self.headers = tuple(headers)
        self._open: list[_TrackedTableBuilder] = parent._open_tables
        self._open.append(self)

    def end_table(self) -> ReferencingBuilder:
        self._open.remove(self)
        return super().end_table()  # type: ignore[return-value]


class ReferencingBuilder(DocumentBuilder):
    """DocumentBuilder plus labels, a resolution pass, and a table of contents."""

    CONTENTS_HEADING = "Contents"

    def __init__(self, title: str, author: str = "unknown", *, contents: bool = True) -> None:
        super().__init__(title, author)
        self._labelled: dict[str, Section] = {}
        self._open_tables: list[_TrackedTableBuilder] = []
        self._contents = contents
        self._resolved: Document | None = None
        self.numbers: dict[str, str] = {}

    # -- structure -----------------------------------------------------------

    def section(self, heading: str, label: str | None = None) -> ReferencingBuilder:
        super().section(heading)
        if label is not None:
            if label in self._labelled:
                raise DocumentBuildError(f"duplicate section label: {label!r}")
            self._labelled[label] = self._stack[-1]  # type: ignore[assignment]
        return self

    def table(self, *headers: str) -> _TrackedTableBuilder:
        if not headers:
            raise DocumentBuildError("a table needs at least one column")
        return _TrackedTableBuilder(self, headers)

    # -- second pass ---------------------------------------------------------

    @staticmethod
    def _number_sections(document: Document) -> list[tuple[Section, str]]:
        """Document order plus Section.level is all dotted numbering needs."""
        counters: list[int] = []
        numbered: list[tuple[Section, str]] = []
        for node in document.walk():
            if isinstance(node, Section):
                counters = counters[: node.level]
                while len(counters) < node.level:
                    counters.append(0)
                counters[node.level - 1] += 1
                numbered.append((node, ".".join(str(c) for c in counters)))
        return numbered

    def _resolve_text(self, text: str, targets: dict[str, str]) -> str:
        def substitute(match: re.Match[str]) -> str:
            label = match.group(1)
            if label not in targets:
                known = ", ".join(sorted(targets)) or "none"
                raise DocumentBuildError(f"unknown reference {label!r}; labelled sections: {known}")
            return targets[label]

        return _TOKEN.sub(substitute, text)

    def _resolve_tree(self, root: Node, targets: dict[str, str]) -> int:
        replaced = 0
        for node in root.walk():
            if isinstance(node, Paragraph):
                before = node.text
                node.text = self._resolve_text(before, targets)
                replaced += len(_TOKEN.findall(before))
            elif isinstance(node, BulletList):
                replaced += sum(len(_TOKEN.findall(i)) for i in node.items)
                node.items = [self._resolve_text(i, targets) for i in node.items]
        return replaced

    def build(self) -> Document:
        if self._resolved is not None:
            return self._resolved
        if self._open_tables:
            unended = ", ".join(t.headers[0] for t in self._open_tables)
            raise DocumentBuildError(
                f"table(s) never handed back with end_table(); first column(s): {unended}"
            )
        document = super().build()  # unclosed sections and empty documents still fail here

        numbered = self._number_sections(document)
        by_section = {id(section): number for section, number in numbered}
        self.numbers = {
            label: by_section[id(section)] for label, section in self._labelled.items()
        }
        targets = {
            label: f'§{self.numbers[label]} "{section.heading}"'
            for label, section in self._labelled.items()
        }
        self._resolve_tree(document, targets)

        if self._contents:
            # Front matter, deliberately NOT a Section: numbering already ran, and a numbered
            # contents entry would renumber every section the references just resolved against.
            entries = [
                "  " * (section.level - 1) + f"{number} {section.heading}"
                for section, number in numbered
            ]
            document.blocks.insert(0, Paragraph(self.CONTENTS_HEADING))
            document.blocks.insert(1, BulletList(entries))

        self._resolved = document
        return document


def build_referencing_report(contents: bool = True) -> ReferencingBuilder:
    return (
        ReferencingBuilder("Q3 Platform Report", author="Infrastructure", contents=contents)
        # A forward reference: "incidents" is two calls away from existing.
        .paragraph(f"Latency improved. The outages are in {ref('incidents')}.")
        .section("Availability", label="availability")
        .paragraph("Two incidents, both inside the error budget.")
        .bullets("api: 99.98%", f"search: 99.91% (see {ref('incidents')})")
        .section("Incidents", label="incidents")
        .paragraph(f"Costs of the same event are in {ref('cost')}.")
        .table("Date", "Service", "Minutes")
        .align(Align.LEFT, Align.LEFT, Align.RIGHT)
        .row("14 Aug", "search", 22)
        .caption("Downtime by incident")
        .end_table()
        .end_section()
        .end_section()
        # A backward reference, from a heading that contains a character HTML must escape.
        .section("Cost of the <fleet> resize", label="cost")
        .paragraph(f"Spend fell 12%, which {ref('availability')} did not predict.")
        .end_section()
    )


def main() -> None:
    builder = build_referencing_report()
    report = builder.build()

    # Numbering comes from document order and Section.level, and the contents did not shift it.
    assert builder.numbers == {
        "availability": "1",
        "incidents": "1.1",
        "cost": "2",
    }, builder.numbers
    print(f"section numbers: {builder.numbers}")

    # The forward reference resolved. It was written before its target existed.
    intro = report.blocks[2]
    assert isinstance(intro, Paragraph)
    assert intro.text == 'Latency improved. The outages are in §1.1 "Incidents".', intro.text
    print(f"forward reference: {intro.text}")

    # A reference inside a bullet resolves too.
    availability = report.blocks[3]
    assert isinstance(availability, Section)
    bullets = availability.blocks[1]
    assert isinstance(bullets, BulletList)
    assert bullets.items[1] == 'search: 99.91% (see §1.1 "Incidents")', bullets.items

    # Contents is front matter: a Paragraph plus a BulletList, no Section, therefore no number.
    assert isinstance(report.blocks[0], Paragraph) and report.blocks[0].text == "Contents"
    toc = report.blocks[1]
    assert isinstance(toc, BulletList)
    assert toc.items == [
        "1 Availability",
        "  1.1 Incidents",
        "2 Cost of the <fleet> resize",
    ], toc.items
    print("contents:\n  " + "\n  ".join(toc.items))

    # Without the contents block the numbers are identical -- the proof that it perturbs nothing.
    plain_numbers = build_referencing_report(contents=False).build()
    assert isinstance(plain_numbers.blocks[0], Paragraph)
    assert plain_numbers.blocks[0].text == intro.text
    print("numbering is unchanged when the contents block is switched off")

    # Escaping is still the renderer's job. The substituted heading carries a literal `<`.
    cost_para = report.blocks[4].blocks[0]
    assert isinstance(cost_para, Paragraph)
    assert cost_para.text == 'Spend fell 12%, which §1 "Availability" did not predict.'
    html = report.render(HtmlRenderer())
    text = report.render(PlainTextRenderer())
    assert "<li>2 Cost of the &lt;fleet&gt; resize</li>" in html, "the TOC entry is escaped"
    assert "  * 2 Cost of the <fleet> resize" in text, "plain text leaves it alone"
    markdown = report.render(MarkdownRenderer())
    assert "- 1 Availability\n-   1.1 Incidents" in markdown, markdown

    # No placeholder survives into any output.
    for rendered in (markdown, html, text):
        assert "[[ref:" not in rendered

    print("\nbuild() now catches two more things")

    # An unknown label fails loudly instead of leaking a placeholder.
    dangling = ReferencingBuilder("Draft").paragraph(f"See {ref('nowhere')}.").section(
        "Only", label="only"
    ).paragraph("body").end_section()
    try:
        dangling.build()
    except DocumentBuildError as exc:
        assert str(exc) == "unknown reference 'nowhere'; labelled sections: only", exc
        print(f"  {exc}")
    else:
        raise AssertionError("an unknown reference should not build")

    # The README's silent-drop: a table that never gets end_table() vanishes without a word.
    silent = DocumentBuilder("Draft").paragraph("intro")
    silent.table("Region", "Revenue").row("EMEA", 12)
    dropped = silent.build()
    assert len(dropped.blocks) == 1, "the core builder loses the table with no error"
    print("  core builder: an abandoned table is dropped silently")

    guarded = ReferencingBuilder("Draft", contents=False).paragraph("intro")
    guarded.table("Region", "Revenue").row("EMEA", 12)
    try:
        guarded.build()
    except DocumentBuildError as exc:
        assert "end_table" in str(exc) and "Region" in str(exc), exc
        print(f"  {exc}")
    else:
        raise AssertionError("an abandoned table should not build")

    # Ending it makes the same builder valid, and the table lands in the tree.
    duplicate = ReferencingBuilder("Draft", contents=False).paragraph("intro")
    duplicate.table("Region", "Revenue").row("EMEA", 12).end_table()
    finished = duplicate.build()
    assert len(finished.blocks) == 2, [type(b).__name__ for b in finished.blocks]

    # Duplicate labels are caught immediately -- that one needs no second pass.
    try:
        ReferencingBuilder("Draft").section("A", label="x").end_section().section("B", label="x")
    except DocumentBuildError as exc:
        assert str(exc) == "duplicate section label: 'x'", exc
        print(f"  {exc}")
    else:
        raise AssertionError("duplicate labels should not build")

    # The inherited invariants still hold: unclosed sections still fail at build.
    try:
        ReferencingBuilder("Draft").section("One").paragraph("x").build()
    except DocumentBuildError as exc:
        assert str(exc) == "unclosed sections: One", exc
        print(f"  {exc}")
    else:
        raise AssertionError("unclosed sections should still fail")

    # build() is idempotent: the contents block is not inserted twice.
    again = builder.build()
    assert again is report and len(again.blocks) == 5, len(again.blocks)

    print("\nextension 2 ok")


if __name__ == "__main__":
    main()
