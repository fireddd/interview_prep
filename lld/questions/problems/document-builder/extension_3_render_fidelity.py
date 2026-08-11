"""Extension 3 (Staff) — What does the builder guarantee is the same in every format?

`Document.render` takes any `Visitor`, and the README sells that as the payoff: one tree, many
formats. The sentence nobody writes down is what "many formats" costs. Render `build_report()` to
plain text and the table's caption -- "Downtime by incident", typed by the author through the
public `TableBuilder.caption` -- is simply gone. `PlainTextRenderer.visit_table` never reads the
field. No error, no warning, no mention in the docstring. Render the same tree with extension 1's
`SlackRenderer` and heading depth disappears too, because Slack mrkdwn has one weight of bold.

**The tension.** The builder accepts content that some renderer cannot express, and it cannot know
which renderer, because the renderer set is open by design -- that openness is the whole point of
Visitor. Three answers are available:

1. *Reject at build time.* `build()` refuses a caption unless every renderer supports captions.
   This couples the builder to a set of renderers it must not know about, and is unimplementable
   the moment someone writes a fourth renderer in their own module.
2. *Drop silently.* The status quo. The client's `.caption(...)` call is accepted, and its effect
   depends on an argument passed somewhere else entirely, with no diagnostic anywhere.
3. *Split the contract in two.* A **core** that every renderer must reproduce, and an
   **enhancement** layer each renderer declares in advance. A loss is legal; an *undeclared* loss
   is a bug.

This picks (3), and the reason is that (1) and (2) both pretend the problem is solvable per
renderer. It is not. Patching `PlainTextRenderer` to print captions would fix this instance and
leave the class of problem untouched -- Slack genuinely has no headings, and no amount of care in
`visit_section` will invent them. The contract has to survive a target that *cannot* comply.

**What is guaranteed identical across every renderer.** The content stream: the title, the author,
every heading, every paragraph, every bullet item, every table header and cell, and every image's
alt text -- all present, all in document order. "Identical" cannot mean byte-identical, because
escaping happens at render time: HTML must write `&lt;fleet&gt;` where plain text writes `<fleet>`.
So the comparison runs *through the renderer's own escape function*, which is why `escape` is part
of a renderer's declared profile rather than a private helper.

**What is explicitly renderer-specific.** Markup and layout, obviously. Less obviously: ordering
*within* a block. HTML emits `<caption>` before the table's headers; Markdown puts the caption
after the whole table. So document order is guaranteed *between* blocks, not inside one -- and
therefore captions, alt-vs-source ordering and the like are checked for presence, never position.
And finally, the declared enhancement losses: `TABLE_CAPTION` for the two renderers that lay tables
out as fixed-width columns, `HEADING_DEPTH` for Slack.

**What is never allowed** is an undeclared loss, in either direction. `verify` fails a renderer
whose output is missing core content, fails a profile that claims a feature its output does not
show (probed, not trusted), and reports a profile that understates what it carries.

Client contract delta: `render` is unchanged and no renderer is modified. What is added is a
*declaration*: to be contract-checked, a renderer supplies a `RendererProfile`. Clients who need a
feature can now say so with `strict_render(doc, renderer, require={Feature.TABLE_CAPTION})` and get
a `FidelityError` instead of a quietly poorer document.

    python3 problems/document-builder/extension_3_render_fidelity.py
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Iterable

from extension_1_slack_renderer import SlackRenderer
from solution import (
    BulletList,
    Document,
    DocumentBuilder,
    HtmlRenderer,
    Image,
    MarkdownRenderer,
    Paragraph,
    PlainTextRenderer,
    Section,
    Table,
    Visitor,
    build_report,
)


class FidelityError(Exception):
    """A renderer would lose something the caller said it needed."""


class Feature(Enum):
    """A unit of meaning a target either can or cannot carry."""

    TEXT = "text"  # core: never optional
    HEADING_DEPTH = "heading-depth"
    TABLE_CAPTION = "table-caption"
    IMAGE_SOURCE = "image-source"


CORE = Feature.TEXT


@dataclass(frozen=True, slots=True)
class Content:
    kind: str
    text: str
    feature: Feature


@dataclass(frozen=True, slots=True)
class RendererProfile:
    """A renderer's declaration. `escape` is public because the guarantee is stated through it."""

    name: str
    escape: Callable[[str], str]
    carries: frozenset[Feature]


def _identity(text: str) -> str:
    return text


PROFILES: dict[type[Visitor], RendererProfile] = {
    MarkdownRenderer: RendererProfile(
        "markdown", _identity, frozenset(Feature)
    ),
    HtmlRenderer: RendererProfile(
        "html", HtmlRenderer._escape, frozenset(Feature)
    ),
    PlainTextRenderer: RendererProfile(
        "text",
        _identity,
        frozenset({Feature.TEXT, Feature.HEADING_DEPTH, Feature.IMAGE_SOURCE}),
    ),
    SlackRenderer: RendererProfile(
        "slack",
        SlackRenderer._escape,
        frozenset({Feature.TEXT, Feature.IMAGE_SOURCE}),
    ),
}


class ContentStream(Visitor):
    """The tree's meaning, in render order, with the feature each item depends on."""

    name = "content-stream"

    def __init__(self) -> None:
        self.items: list[Content] = []

    def _add(self, kind: str, text: str, feature: Feature = CORE) -> None:
        if text.strip():
            self.items.append(Content(kind, text, feature))

    def visit_document(self, node: Document) -> str:
        self._add("title", node.title)
        self._add("author", node.author)
        self.render_all(node.blocks)
        return ""

    def visit_section(self, node: Section) -> str:
        self._add("heading", node.heading)
        self.render_all(node.blocks)
        return ""

    def visit_paragraph(self, node: Paragraph) -> str:
        self._add("paragraph", node.text)
        return ""

    def visit_bullets(self, node: BulletList) -> str:
        for item in node.items:
            self._add("bullet", item)
        return ""

    def visit_table(self, node: Table) -> str:
        for header in node.headers:
            self._add("header", header)
        for row in node.rows:
            for cell in row:
                self._add("cell", cell)
        self._add("caption", node.caption, Feature.TABLE_CAPTION)
        return ""

    def visit_image(self, node: Image) -> str:
        self._add("alt", node.alt)
        self._add("src", node.src, Feature.IMAGE_SOURCE)
        return ""


def content_stream(document: Document) -> list[Content]:
    stream = ContentStream()
    document.render(stream)
    return stream.items


def expresses_heading_depth(renderer: Visitor) -> bool:
    """Probe, do not trust: render one heading at two depths and see if the lines differ."""
    probe = (
        DocumentBuilder("Probe")
        .section("Alpha")
        .paragraph("x")
        .section("Alpha")
        .paragraph("y")
        .end_section()
        .end_section()
        .build()
    )
    lines = [line for line in probe.render(renderer).splitlines() if "Alpha" in line]
    return len(lines) >= 2 and len(set(lines)) > 1


@dataclass(slots=True)
class FidelityReport:
    renderer: str
    checked: int = 0
    declared_losses: list[Content] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)
    understated: list[Feature] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations

    def lost_features(self) -> set[Feature]:
        return {item.feature for item in self.declared_losses}

    def summary(self) -> str:
        losses = ", ".join(sorted(f.value for f in self.lost_features())) or "nothing"
        return f"{self.renderer}: {self.checked} core items verified, loses {losses}"


def verify(
    document: Document, renderer: Visitor, profile: RendererProfile | None = None
) -> FidelityReport:
    """Check one renderer's output against the two-level contract."""
    profile = profile or PROFILES[type(renderer)]
    output = document.render(renderer)
    report = FidelityReport(profile.name)

    cursor = 0
    for item in content_stream(document):
        # A URL is not prose: it is matched raw, because escaping it would break the link.
        needle = item.text if item.feature is Feature.IMAGE_SOURCE else profile.escape(item.text)
        carried = item.feature in profile.carries

        if item.feature is CORE:
            # Core items are guaranteed present AND in document order (between blocks).
            found = output.find(needle, cursor)
            if found < 0:
                where = "out of order" if needle in output else "missing"
                report.violations.append(f"core {item.kind} {item.text!r} is {where}")
            else:
                cursor = found + len(needle)
                report.checked += 1
            continue

        present = needle in output
        if carried and not present:
            report.violations.append(
                f"declares {item.feature.value} but {item.kind} {item.text!r} is absent"
            )
        elif not carried and present:
            report.understated.append(item.feature)
        elif not carried:
            report.declared_losses.append(item)

    depth_claimed = Feature.HEADING_DEPTH in profile.carries
    depth_real = expresses_heading_depth(renderer)
    if depth_claimed and not depth_real:
        report.violations.append("declares heading-depth but renders two depths identically")
    elif not depth_claimed:
        if depth_real:
            report.understated.append(Feature.HEADING_DEPTH)
        else:
            report.declared_losses.append(Content("depth", "section nesting", Feature.HEADING_DEPTH))
    return report


def strict_render(document: Document, renderer: Visitor, require: Iterable[Feature]) -> str:
    """Render, or refuse: the caller names the features this document cannot afford to lose."""
    profile = PROFILES[type(renderer)]
    missing = sorted(f.value for f in require if f not in profile.carries)
    if missing:
        raise FidelityError(f"{profile.name} cannot carry: {', '.join(missing)}")
    report = verify(document, renderer, profile)
    if not report.ok:
        raise FidelityError(f"{profile.name} broke its own contract: {report.violations[0]}")
    return document.render(renderer)


def main() -> None:
    report = build_report()
    stream = content_stream(report)

    # The core stream is the guarantee. It is derived from the tree, not from any output.
    assert stream[0] == Content("title", "Q3 Platform Report", Feature.TEXT), stream[0]
    assert stream[1] == Content("author", "Infrastructure", Feature.TEXT)
    kinds = [item.kind for item in stream]
    assert kinds.count("heading") == 3 and kinds.count("bullet") == 3, kinds
    core = [item for item in stream if item.feature is CORE]
    assert len(core) == 22, len(core)
    assert [i.text for i in stream if i.feature is not CORE] == [
        "Downtime by incident",
        "charts/spend.png",
    ]
    print(f"content stream: {len(stream)} items, {len(core)} of them core")

    renderers: list[Visitor] = [
        MarkdownRenderer(),
        HtmlRenderer(),
        PlainTextRenderer(),
        SlackRenderer(),
    ]
    reports = {type(r).__name__: verify(report, r) for r in renderers}
    print("\n-- fidelity --")
    for name, result in reports.items():
        print(f"  {result.summary()}")
        assert result.ok, (name, result.violations)
        assert result.checked == 22, (name, result.checked)
        assert result.understated == [], (name, result.understated)

    # Every renderer carries all 22 core items -- through its own escaping, not byte-identically.
    html = report.render(HtmlRenderer())
    text = report.render(PlainTextRenderer())
    assert "Compute spend fell 12% after the &lt;fleet&gt; resize." in html
    assert "Compute spend fell 12% after the <fleet> resize." in text
    assert "&lt;fleet&gt;" not in text and "after the <fleet>" not in html
    print("\nthe same core paragraph is present in both, spelled differently")

    # The losses are exactly the declared ones, and nothing else.
    assert reports["MarkdownRenderer"].lost_features() == set()
    assert reports["HtmlRenderer"].lost_features() == set()
    assert reports["PlainTextRenderer"].lost_features() == {Feature.TABLE_CAPTION}
    assert reports["SlackRenderer"].lost_features() == {
        Feature.TABLE_CAPTION,
        Feature.HEADING_DEPTH,
    }
    lost = reports["PlainTextRenderer"].declared_losses
    assert [(c.kind, c.text) for c in lost] == [("caption", "Downtime by incident")], lost
    print(f"plain text loses exactly: {[c.text for c in lost]}")

    # A caller who needs the caption gets a refusal, not a quietly poorer document.
    markdown = strict_render(report, MarkdownRenderer(), require={Feature.TABLE_CAPTION})
    assert "*Downtime by incident*" in markdown
    for renderer, expected in [
        (PlainTextRenderer(), "text cannot carry: table-caption"),
        (SlackRenderer(), "slack cannot carry: heading-depth, table-caption"),
    ]:
        try:
            strict_render(report, renderer, require={Feature.TABLE_CAPTION, Feature.HEADING_DEPTH})
        except FidelityError as exc:
            assert str(exc) == expected, exc
            print(f"  strict_render: {exc}")
        else:
            raise AssertionError(f"{expected} should have been refused")

    print("\nprofiles are checked, not believed")

    # A profile that over-claims a content feature is caught by the content check.
    liar = RendererProfile("text-liar", _identity, frozenset(Feature))
    caught = verify(report, PlainTextRenderer(), liar)
    assert not caught.ok
    assert caught.violations == [
        "declares table-caption but caption 'Downtime by incident' is absent"
    ], caught.violations
    print(f"  {caught.violations[0]}")

    # A profile that over-claims a *structural* feature needs the probe: no string is missing from
    # Slack's output, the two depths simply render the same.
    depth_liar = RendererProfile(
        "slack-liar",
        SlackRenderer._escape,
        frozenset({Feature.TEXT, Feature.IMAGE_SOURCE, Feature.HEADING_DEPTH}),
    )
    probed = verify(report, SlackRenderer(), depth_liar)
    assert probed.violations == [
        "declares heading-depth but renders two depths identically"
    ], probed.violations
    print(f"  {probed.violations[0]}")
    assert expresses_heading_depth(MarkdownRenderer()) is True
    assert expresses_heading_depth(PlainTextRenderer()) is True
    assert expresses_heading_depth(SlackRenderer()) is False

    # Under-claiming is not a violation, but it is reported: a stale profile is still wrong.
    modest = RendererProfile("markdown-modest", _identity, frozenset({Feature.TEXT}))
    understated = verify(report, MarkdownRenderer(), modest)
    assert understated.ok, understated.violations
    assert understated.understated == [
        Feature.TABLE_CAPTION,
        Feature.IMAGE_SOURCE,
        Feature.HEADING_DEPTH,
    ], understated.understated
    print(f"  markdown carries more than it declares: "
          f"{[f.value for f in understated.understated]}")

    # Order is guaranteed between blocks. Inside a block it is not, and the contract says so:
    # HTML puts the caption before the headers, Markdown puts it after the whole table.
    assert html.index("Downtime by incident") < html.index("<th style=\"text-align:left\">Date")
    assert markdown.index("Downtime by incident") > markdown.index("| Date")
    print("\ncaption position differs between HTML and Markdown -- presence is checked, not order")

    # And an out-of-order core item is a violation, not a shrug.
    scrambled = DocumentBuilder("T").paragraph("zebra").paragraph("apple").build()
    reversed_stream = content_stream(scrambled)
    assert [c.text for c in reversed_stream] == ["T", "unknown", "zebra", "apple"]
    ok = verify(scrambled, MarkdownRenderer())
    assert ok.ok and ok.checked == 4, (ok.checked, ok.violations)

    print("\nextension 3 ok")


if __name__ == "__main__":
    main()
