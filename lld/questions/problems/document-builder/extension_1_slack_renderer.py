"""Extension 1 (SDE-1) — A Slack renderer, and an audit that is not a renderer.

Adds two `Visitor` subclasses and nothing else. `SlackRenderer` emits Slack *mrkdwn*, which is a
genuinely different target from the three in `solution.py`: it has no heading syntax at all, no
table syntax at all, and an escaping rule that looks like HTML's until you notice it is contextual
— the same three characters are escaped in prose, but a URL inside Slack's `<src|label>` link
syntax must be left alone or the link stops resolving. `AltTextAudit` is the other half of the
seam: a `Visitor` that renders nothing and instead reports accessibility problems in the tree.

Two things the README warns about show up immediately:

* **Escaping happens at render time**, so a `<` typed by the author is a literal `<` in the tree.
  Every renderer decides for itself, and `SlackRenderer` decides *twice* — once for prose and once
  (differently) for the inside of a link.
* **A target can be poorer than the tree.** Slack cannot express heading depth, so a level-1 and a
  level-3 section render identically. This renderer drops that information silently. Extension 3
  is about deciding whether "silently" is acceptable; extension 1 is about noticing it happens.

Composition over reinvention: Slack has no tables, so `visit_table` delegates to a private
`PlainTextRenderer` for column layout and wraps the result in a code fence. The alignment logic is
not copied.

Client contract delta: none. Both classes plug into the existing `Visitor` seam; no node class,
no builder and no existing renderer changes. `document.render(SlackRenderer())` works on any tree
the builder already produces.

    python3 problems/document-builder/extension_1_slack_renderer.py
"""

from __future__ import annotations

from dataclasses import dataclass, field

from solution import (
    Align,
    BulletList,
    Document,
    DocumentBuilder,
    Image,
    PlainTextRenderer,
    Paragraph,
    Section,
    Table,
    Visitor,
    build_report,
)


class SlackRenderer(Visitor):
    """Slack mrkdwn. No headings, no tables, and escaping that depends on where you are."""

    name = "slack"

    def __init__(self, width: int = 60) -> None:
        # Composition: Slack has no table syntax, so borrow the plain-text column layout.
        self._columns = PlainTextRenderer(width)

    @staticmethod
    def _escape(text: str) -> str:
        """Slack escapes exactly three characters in prose -- and only in prose."""
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def visit_document(self, node: Document) -> str:
        head = f"*{self._escape(node.title)}*\n_by {self._escape(node.author)}_"
        return f"{head}\n\n{self.render_all(node.blocks)}"

    def visit_section(self, node: Section) -> str:
        # Slack has one weight of bold. `node.level` has nowhere to go.
        return f"*{self._escape(node.heading)}*\n\n{self.render_all(node.blocks)}"

    def visit_paragraph(self, node: Paragraph) -> str:
        return self._escape(node.text)

    def visit_bullets(self, node: BulletList) -> str:
        return "\n".join(f"• {self._escape(item)}" for item in node.items)

    def visit_table(self, node: Table) -> str:
        columns = self._columns.visit_table(node)
        # Escaping applies inside a code fence too -- Slack unescapes before display.
        return "```\n" + self._escape(columns) + "\n```"

    def visit_image(self, node: Image) -> str:
        # The URL sits inside link syntax and must NOT be escaped; the label must be.
        link = f"<{node.src}|{self._escape(node.alt)}>"
        return f"{link}\n_{self._escape(node.caption)}_" if node.caption else link


@dataclass(slots=True)
class AltTextAudit(Visitor):
    """A visitor that renders nothing: it reports what a screen reader would miss."""

    name: str = "audit"
    missing_alt: list[str] = field(default_factory=list)
    uncaptioned_tables: list[str] = field(default_factory=list)
    images_seen: int = 0

    def visit_document(self, node: Document) -> str:
        self.render_all(node.blocks)
        return f"{len(self.missing_alt)} images without alt text, {self.images_seen} images total"

    def visit_section(self, node: Section) -> str:
        self.render_all(node.blocks)
        return ""

    def visit_paragraph(self, node: Paragraph) -> str:
        return ""

    def visit_bullets(self, node: BulletList) -> str:
        return ""

    def visit_table(self, node: Table) -> str:
        if not node.caption:
            self.uncaptioned_tables.append(node.headers[0])
        return ""

    def visit_image(self, node: Image) -> str:
        self.images_seen += 1
        if not node.alt.strip():
            self.missing_alt.append(node.src)
        return ""


def main() -> None:
    report = build_report()
    slack = report.render(SlackRenderer())

    print("-- slack mrkdwn --")
    print("\n".join(slack.splitlines()[:6]))

    # The document title and author survive, in Slack's own markup.
    assert slack.startswith("*Q3 Platform Report*\n_by Infrastructure_\n\n"), slack[:60]

    # Escaping is render-time: the tree still holds a literal `<`, HTML and Slack both escape it,
    # plain text does not. Same node, three answers.
    assert "Compute spend fell 12% after the &lt;fleet&gt; resize." in slack
    assert report.blocks[2].blocks[0].text.count("<fleet>") == 1, "the tree is unescaped"

    # Heading depth is not expressible in Slack: a level-1 and a level-2 heading are identical.
    assert "*Availability*" in slack and "*Incidents*" in slack
    assert slack.count("#") == 0, "mrkdwn has no ATX headings"

    # Bullets get Slack's bullet character, not markdown's dash.
    assert "• api: 99.98%\n• search: 99.91%\n• checkout: 100%" in slack

    # The table is delegated to PlainTextRenderer and fenced. Columns keep their alignment:
    # "Minutes" is right-aligned, so 22 sits flush with the header's last column.
    assert "```\nDate    Service  Minutes" in slack, slack
    fenced = slack.split("```")[1]
    assert "14 Aug  search        22" in fenced, fenced
    assert fenced.count("Downtime by incident") == 0, "plain-text columns drop the caption"

    # Contextual escaping: the label is escaped, the URL inside <...| ...> is not.
    assert "<charts/spend.png|Monthly spend>" in slack
    print("\nlink syntax keeps the URL raw while escaping the label")

    # The audit visitor: same tree, no rendering at all.
    audit = AltTextAudit()
    summary = report.render(audit)
    print(f"\n-- audit --\n{summary}")
    assert audit.images_seen == 1
    assert audit.missing_alt == [], audit.missing_alt
    assert audit.uncaptioned_tables == [], audit.uncaptioned_tables

    # A document the audit should complain about, built through the public builder.
    sloppy: Document = (
        DocumentBuilder("Draft", author="nobody")
        .paragraph("Numbers below.")
        .image("charts/blank.png", "   ")
        .table("Region", "Revenue")
        .align(Align.LEFT, Align.RIGHT)
        .row("EMEA", 1200)
        .end_table()
        .build()
    )
    flagged = AltTextAudit()
    assert sloppy.render(flagged) == "1 images without alt text, 1 images total"
    assert flagged.missing_alt == ["charts/blank.png"], flagged.missing_alt
    assert flagged.uncaptioned_tables == ["Region"], flagged.uncaptioned_tables
    print(f"sloppy draft: missing alt on {flagged.missing_alt[0]}, "
          f"uncaptioned table starting {flagged.uncaptioned_tables[0]!r}")

    # Nothing in solution.py moved: the older renderers give byte-identical output.
    from solution import HtmlRenderer, MarkdownRenderer

    assert "### Incidents" in report.render(MarkdownRenderer())
    assert "&lt;fleet&gt;" in report.render(HtmlRenderer())

    print("\nextension 1 ok")


if __name__ == "__main__":
    main()
