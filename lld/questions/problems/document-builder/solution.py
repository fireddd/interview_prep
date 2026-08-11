"""Document Builder -- a fluent Builder assembling a Composite tree rendered by Visitors.

Central abstraction: Node is a composable document element (sections nest, blocks are leaves);
DocumentBuilder assembles the tree with a section stack and validates as it goes; every output
format is a Visitor over the finished tree. Patterns: Builder (DocumentBuilder, TableBuilder),
Composite (Section holds Nodes), Visitor (renderers and analyses), Strategy in effect -- adding
a format is one class and touches no node.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterator, Sequence

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class DocumentBuildError(Exception):
    """The builder was driven into an invalid state."""


# ---------------------------------------------------------------------------
# Node tree -- Composite
# ---------------------------------------------------------------------------


class Node(ABC):
    """A document element. Nodes carry structure and content, never formatting."""

    __slots__ = ()

    @abstractmethod
    def accept(self, visitor: Visitor) -> str: ...

    def children(self) -> Sequence[Node]:
        return ()

    def walk(self) -> Iterator[Node]:
        yield self
        for child in self.children():
            yield from child.walk()


@dataclass(slots=True)
class Paragraph(Node):
    text: str

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_paragraph(self)


@dataclass(slots=True)
class BulletList(Node):
    items: list[str]

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_bullets(self)


class Align(Enum):
    LEFT = "left"
    RIGHT = "right"


@dataclass(slots=True)
class Table(Node):
    headers: list[str]
    rows: list[list[str]]
    aligns: list[Align]
    caption: str = ""

    def column_widths(self) -> list[int]:
        widths = [len(h) for h in self.headers]
        for row in self.rows:
            widths = [max(w, len(cell)) for w, cell in zip(widths, row)]
        return widths

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_table(self)


@dataclass(slots=True)
class Image(Node):
    src: str
    alt: str
    caption: str = ""

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_image(self)


@dataclass(slots=True)
class Section(Node):
    """The composite: a heading plus an ordered list of blocks, which may include Sections."""

    heading: str
    level: int
    blocks: list[Node] = field(default_factory=list)

    def children(self) -> Sequence[Node]:
        return tuple(self.blocks)

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_section(self)


@dataclass(slots=True)
class Document(Node):
    title: str
    author: str
    blocks: list[Node] = field(default_factory=list)

    def children(self) -> Sequence[Node]:
        return tuple(self.blocks)

    def accept(self, visitor: Visitor) -> str:
        return visitor.visit_document(self)

    def render(self, visitor: Visitor) -> str:
        return self.accept(visitor)


# ---------------------------------------------------------------------------
# Visitor
# ---------------------------------------------------------------------------


class Visitor(ABC):
    """One method per node type. Adding a format is a class; adding a node type is a method."""

    @abstractmethod
    def visit_document(self, node: Document) -> str: ...

    @abstractmethod
    def visit_section(self, node: Section) -> str: ...

    @abstractmethod
    def visit_paragraph(self, node: Paragraph) -> str: ...

    @abstractmethod
    def visit_bullets(self, node: BulletList) -> str: ...

    @abstractmethod
    def visit_table(self, node: Table) -> str: ...

    @abstractmethod
    def visit_image(self, node: Image) -> str: ...

    def render_all(self, nodes: Sequence[Node], separator: str = "\n\n") -> str:
        return separator.join(child.accept(self) for child in nodes)


class MarkdownRenderer(Visitor):
    """GitHub-flavoured Markdown. Heading depth comes from the node, not from a counter."""

    name = "markdown"

    def visit_document(self, node: Document) -> str:
        head = f"# {node.title}\n\n*by {node.author}*"
        return f"{head}\n\n{self.render_all(node.blocks)}\n"

    def visit_section(self, node: Section) -> str:
        hashes = "#" * min(node.level + 1, 6)
        return f"{hashes} {node.heading}\n\n{self.render_all(node.blocks)}"

    def visit_paragraph(self, node: Paragraph) -> str:
        return node.text

    def visit_bullets(self, node: BulletList) -> str:
        return "\n".join(f"- {item}" for item in node.items)

    def visit_table(self, node: Table) -> str:
        widths = node.column_widths()
        def line(cells: Sequence[str]) -> str:
            padded = [c.ljust(w) for c, w in zip(cells, widths)]
            return "| " + " | ".join(padded) + " |"

        rule = "| " + " | ".join(
            ("-" * (w - 1) + ":") if a is Align.RIGHT else "-" * w
            for w, a in zip(widths, node.aligns)
        ) + " |"
        body = "\n".join(line(row) for row in node.rows)
        table = f"{line(node.headers)}\n{rule}\n{body}"
        return f"{table}\n\n*{node.caption}*" if node.caption else table

    def visit_image(self, node: Image) -> str:
        return f"![{node.alt}]({node.src})" + (f"\n\n*{node.caption}*" if node.caption else "")


class HtmlRenderer(Visitor):
    """Semantic HTML. Same tree, different escaping rules and different nesting."""

    name = "html"

    @staticmethod
    def _escape(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def visit_document(self, node: Document) -> str:
        return (
            f"<article>\n<h1>{self._escape(node.title)}</h1>\n"
            f'<p class="byline">{self._escape(node.author)}</p>\n'
            f"{self.render_all(node.blocks, chr(10))}\n</article>"
        )

    def visit_section(self, node: Section) -> str:
        tag = f"h{min(node.level + 1, 6)}"
        return (
            f"<section>\n<{tag}>{self._escape(node.heading)}</{tag}>\n"
            f"{self.render_all(node.blocks, chr(10))}\n</section>"
        )

    def visit_paragraph(self, node: Paragraph) -> str:
        return f"<p>{self._escape(node.text)}</p>"

    def visit_bullets(self, node: BulletList) -> str:
        items = "".join(f"<li>{self._escape(i)}</li>" for i in node.items)
        return f"<ul>{items}</ul>"

    def visit_table(self, node: Table) -> str:
        head = "".join(
            f'<th style="text-align:{a.value}">{self._escape(h)}</th>'
            for h, a in zip(node.headers, node.aligns)
        )
        body = "".join(
            "<tr>" + "".join(f"<td>{self._escape(c)}</td>" for c in row) + "</tr>"
            for row in node.rows
        )
        caption = f"<caption>{self._escape(node.caption)}</caption>" if node.caption else ""
        return f"<table>{caption}<tr>{head}</tr>{body}</table>"

    def visit_image(self, node: Image) -> str:
        img = f'<img src="{node.src}" alt="{self._escape(node.alt)}">'
        return f"<figure>{img}<figcaption>{self._escape(node.caption)}</figcaption></figure>"


class PlainTextRenderer(Visitor):
    """No markup at all: indentation, underlines and aligned columns. The email fallback."""

    name = "text"

    def __init__(self, width: int = 76) -> None:
        self.width = width

    def visit_document(self, node: Document) -> str:
        rule = "=" * min(len(node.title), self.width)
        return f"{node.title}\n{rule}\nby {node.author}\n\n{self.render_all(node.blocks)}"

    def visit_section(self, node: Section) -> str:
        indent = "  " * (node.level - 1)
        underline = "-" if node.level == 1 else "."
        head = f"{indent}{node.heading}\n{indent}{underline * len(node.heading)}"
        return f"{head}\n{self.render_all(node.blocks)}"

    def visit_paragraph(self, node: Paragraph) -> str:
        return node.text

    def visit_bullets(self, node: BulletList) -> str:
        return "\n".join(f"  * {item}" for item in node.items)

    def visit_table(self, node: Table) -> str:
        widths = node.column_widths()
        def line(cells: Sequence[str]) -> str:
            return "  ".join(
                cell.rjust(w) if a is Align.RIGHT else cell.ljust(w)
                for cell, w, a in zip(cells, widths, node.aligns)
            ).rstrip()

        rows = "\n".join(line(row) for row in node.rows)
        return f"{line(node.headers)}\n{'-' * min(sum(widths) + 2 * len(widths), self.width)}\n{rows}"

    def visit_image(self, node: Image) -> str:
        return f"[image: {node.alt} -- {node.src}]" + (f" ({node.caption})" if node.caption else "")


class OutlineVisitor(Visitor):
    """Not a renderer: collects headings into a table of contents.

    This is the payoff for Visitor. A new analysis needs no change to any node class.
    """

    name = "outline"

    def __init__(self) -> None:
        self.entries: list[tuple[int, str]] = []
        self.words = 0

    def visit_document(self, node: Document) -> str:
        self.render_all(node.blocks)
        return "\n".join("  " * (lvl - 1) + f"{lvl}. {title}" for lvl, title in self.entries)

    def visit_section(self, node: Section) -> str:
        self.entries.append((node.level, node.heading))
        self.render_all(node.blocks)
        return ""

    def visit_paragraph(self, node: Paragraph) -> str:
        self.words += len(node.text.split())
        return ""

    def visit_bullets(self, node: BulletList) -> str:
        self.words += sum(len(i.split()) for i in node.items)
        return ""

    def visit_table(self, node: Table) -> str:
        return ""

    def visit_image(self, node: Image) -> str:
        return ""


# ---------------------------------------------------------------------------
# Builders
# ---------------------------------------------------------------------------


class TableBuilder:
    """Nested builder: validates row width as rows arrive, then hands control back."""

    def __init__(self, parent: DocumentBuilder, headers: Sequence[str]) -> None:
        self._parent = parent
        self._table = Table(list(headers), [], [Align.LEFT] * len(headers))

    def align(self, *aligns: Align) -> TableBuilder:
        if len(aligns) != len(self._table.headers):
            raise DocumentBuildError("alignment count must match the header count")
        self._table.aligns = list(aligns)
        return self

    def row(self, *cells: object) -> TableBuilder:
        if len(cells) != len(self._table.headers):
            raise DocumentBuildError(
                f"row has {len(cells)} cells but the table has {len(self._table.headers)} columns"
            )
        self._table.rows.append([str(c) for c in cells])
        return self

    def caption(self, text: str) -> TableBuilder:
        self._table.caption = text
        return self

    def end_table(self) -> DocumentBuilder:
        return self._parent._append(self._table)


class DocumentBuilder:
    """Fluent assembly with an explicit section stack.

    The stack is what makes nesting expressible in a flat call chain, and closing it is the
    caller's job precisely so that a forgotten `end_section` is caught at build time.
    """

    def __init__(self, title: str, author: str = "unknown") -> None:
        self._document = Document(title, author)
        self._stack: list[Section | Document] = [self._document]

    # -- structure -----------------------------------------------------------

    def section(self, heading: str) -> DocumentBuilder:
        level = len(self._stack)
        section = Section(heading, level)
        self._append(section)
        self._stack.append(section)
        return self

    def end_section(self) -> DocumentBuilder:
        if len(self._stack) == 1:
            raise DocumentBuildError("end_section called with no section open")
        self._stack.pop()
        return self

    # -- content -------------------------------------------------------------

    def paragraph(self, text: str) -> DocumentBuilder:
        return self._append(Paragraph(text.strip()))

    def bullets(self, *items: str) -> DocumentBuilder:
        if not items:
            raise DocumentBuildError("a bullet list needs at least one item")
        return self._append(BulletList(list(items)))

    def image(self, src: str, alt: str, caption: str = "") -> DocumentBuilder:
        return self._append(Image(src, alt, caption))

    def table(self, *headers: str) -> TableBuilder:
        if not headers:
            raise DocumentBuildError("a table needs at least one column")
        return TableBuilder(self, headers)

    def _append(self, node: Node) -> DocumentBuilder:
        self._stack[-1].blocks.append(node)
        return self

    # -- finish --------------------------------------------------------------

    def build(self) -> Document:
        if len(self._stack) != 1:
            open_sections = [s.heading for s in self._stack[1:] if isinstance(s, Section)]
            raise DocumentBuildError(f"unclosed sections: {', '.join(open_sections)}")
        if not self._document.blocks:
            raise DocumentBuildError("document has no content")
        return self._document


# ---------------------------------------------------------------------------
# Demo
# ---------------------------------------------------------------------------


def build_report() -> Document:
    return (
        DocumentBuilder("Q3 Platform Report", author="Infrastructure")
        .paragraph("Latency improved and cost fell. Details below.")
        .section("Availability")
        .paragraph("Two incidents, both resolved inside the error budget.")
        .bullets("api: 99.98%", "search: 99.91%", "checkout: 100%")
        .section("Incidents")
        .paragraph("The 14 August event was a bad config rollout.")
        .table("Date", "Service", "Minutes")
        .align(Align.LEFT, Align.LEFT, Align.RIGHT)
        .row("14 Aug", "search", 22)
        .row("02 Sep", "api", 7)
        .caption("Downtime by incident")
        .end_table()
        .end_section()
        .end_section()
        .section("Cost")
        .paragraph("Compute spend fell 12% after the <fleet> resize.")
        .image("charts/spend.png", "Monthly spend", "Spend by month, USD")
        .end_section()
        .build()
    )


def demo() -> None:
    report = build_report()
    print(f"built a document with {sum(1 for _ in report.walk())} nodes")
    assert isinstance(report.blocks[1], Section)

    print("\n-- markdown --")
    markdown = report.render(MarkdownRenderer())
    print("\n".join(markdown.splitlines()[14:24]))
    assert "### Incidents" in markdown, "a nested section gets a deeper heading"
    assert "| Date   | Service | Minutes |" in markdown, markdown
    assert "------:" in markdown, "the right-aligned column keeps its marker"

    print("\n-- plain text (same tree) --")
    text = report.render(PlainTextRenderer())
    print("\n".join(text.splitlines()[:5]))
    assert "Availability\n-----------" in text
    assert "[image: Monthly spend" in text
    assert "<" in text and "&lt;" not in text, "plain text does not escape"

    print("\n-- html (same tree) --")
    html = report.render(HtmlRenderer())
    print("\n".join(html.splitlines()[14:18]))
    assert "&lt;fleet&gt;" in html, "HTML escapes what plain text leaves alone"
    assert html.count("<section>") == 3 and html.count("</section>") == 3
    assert '<th style="text-align:right">Minutes</th>' in html

    print("\n-- a visitor that is not a renderer --")
    outline = OutlineVisitor()
    print(report.render(outline))
    assert outline.entries == [
        (1, "Availability"),
        (2, "Incidents"),
        (1, "Cost"),
    ], outline.entries
    print(f"  {outline.words} words across {len(outline.entries)} sections")
    assert outline.words == 38, outline.words

    print("\nthe builder validates as you go")
    for description, action in [
        ("a row with the wrong number of cells", lambda: DocumentBuilder("x").table("a", "b").row(1)),
        ("closing a section that was never opened", lambda: DocumentBuilder("x").end_section()),
        ("an empty bullet list", lambda: DocumentBuilder("x").bullets()),
        ("a document with no content", lambda: DocumentBuilder("x").build()),
    ]:
        try:
            action()
        except DocumentBuildError as exc:
            print(f"  {description}: {exc}")
        else:
            raise AssertionError(description)

    print("\nforgetting end_section fails at build, not silently")
    partial = DocumentBuilder("Draft").section("One").paragraph("text").section("Two")
    try:
        partial.build()
    except DocumentBuildError as exc:
        print(f"  {exc}")
    else:
        raise AssertionError("unclosed sections should have failed")
    assert partial.end_section().end_section().build().title == "Draft"
    print("  closing both sections makes the same builder valid")

    print("\nall document-builder assertions passed")


if __name__ == "__main__":
    demo()
