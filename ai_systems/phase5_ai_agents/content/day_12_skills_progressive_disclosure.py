"""
=============================================================================
Day 12 — Agent Skills & Progressive Disclosure
=============================================================================

Probed at: Anthropic and teams asking "how do you give an agent lots of
task-specific know-how without bloating every prompt?" Tool use (Day 10) gives
an agent CAPABILITIES; skills give it PROCEDURAL KNOWLEDGE — the workflow,
conventions, and gotchas for a task — loaded only when relevant.

A SKILL is just a folder on disk with a `SKILL.md` file:

    pdf-processing/
      SKILL.md          <- required: frontmatter (name, description) + body
      reference.md      <- optional bundled files, loaded on demand
      scripts/fill.py   <- optional helper code the agent can run

    ---
    name: pdf-processing
    description: Fill and extract fields from PDF forms. Use when the user
                 asks to complete, read, or merge PDF documents.
    ---
    # How to process PDFs
    1. Use scripts/fill.py to set field values...
    (the full procedure, which can be long)

-----------------------------------------------------------------------------
PROGRESSIVE DISCLOSURE — the whole idea
-----------------------------------------------------------------------------
You might have 50 skills. Pasting all 50 full bodies into every request would
blow the context window and drown the model in irrelevant instructions. Instead
skills load in LEVELS:

  LEVEL 1 (always in context): just each skill's NAME + one-line DESCRIPTION.
          Cheap — a few dozen tokens per skill. This is the "menu."
  LEVEL 2 (on demand): when the task matches a skill, the agent reads that
          skill's full SKILL.md body. Only the RELEVANT procedure enters context.
  LEVEL 3 (as needed): the body points to bundled files/scripts the agent opens
          or runs only when it reaches that step.

So the FIXED context stays tiny and constant regardless of how many skills you
have; DETAIL is pulled in just-in-time. Same principle as MCP tool discovery
(Day 11) and tool-search — keep the always-loaded surface small, load the rest
lazily.

    naive:        [full skill 1][full skill 2]...[full skill 50]  <- always
    progressive:  [desc][desc]...[desc 50]  +  [full body of the 1 you need]

-----------------------------------------------------------------------------
SKILLS vs PROMPTS vs TOOLS vs MCP (say the distinction)
-----------------------------------------------------------------------------
  - TOOL: a function the model can call (Day 10). A capability.
  - MCP:  the protocol that DELIVERS tools/resources from a server (Day 11).
  - PROMPT: instructions for ONE conversation, provided up front.
  - SKILL: reusable, file-based expertise loaded ON DEMAND across many tasks.
           Composable (the agent can use several at once) and model-agnostic —
           it's just files the harness surfaces.

This is a clearly-labeled IN-PROCESS SIMULATION: a `SkillRegistry` holds skills,
a keyword matcher stands in for the model's relevance judgement, and we count
"tokens" as characters to show the context savings concretely.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Skill:
    name: str
    description: str                     # Level 1 — always in context
    body: str                            # Level 2 — loaded on demand
    files: dict[str, str] = field(default_factory=dict)   # Level 3 — as needed
    triggers: tuple[str, ...] = ()       # keywords a matcher uses (stands in
                                         # for the model's relevance judgement)

    def card(self) -> str:
        """The Level-1 menu entry: name + description only."""
        return f"- {self.name}: {self.description}"


class SkillRegistry:
    def __init__(self):
        self._skills: list[Skill] = []

    def add(self, skill: Skill) -> None:
        self._skills.append(skill)

    # --- Level 1: the always-loaded menu ---
    def menu(self) -> str:
        return "\n".join(s.card() for s in self._skills)

    # --- relevance: which skills does this task match? ---
    def match(self, task: str) -> list[Skill]:
        t = task.lower()
        return [s for s in self._skills if any(k in t for k in s.triggers)]

    # --- Level 2: load a matched skill's full body ---
    def load_body(self, skill: Skill) -> str:
        return skill.body

    # --- Level 3: open a bundled file when a step needs it ---
    def open_file(self, skill: Skill, path: str) -> str:
        return skill.files[path]


def _tokens(text: str) -> int:
    """Crude token proxy (chars) — enough to compare context sizes concretely."""
    return len(text)


def context_naive(reg: SkillRegistry) -> int:
    """Every skill's FULL body is always in context (the anti-pattern)."""
    return sum(_tokens(s.description) + _tokens(s.body) for s in reg._skills)


def context_progressive(reg: SkillRegistry, task: str) -> tuple[int, list[str]]:
    """Level-1 menu for ALL skills + Level-2 body for only the MATCHED ones."""
    used = _tokens(reg.menu())
    loaded = []
    for s in reg.match(task):
        used += _tokens(reg.load_body(s))
        loaded.append(s.name)
    return used, loaded


# --- Build a registry with a few skills -------------------------------------

def build_registry() -> SkillRegistry:
    reg = SkillRegistry()
    reg.add(Skill(
        "pdf-forms",
        "Fill and extract fields from PDF forms. Use for completing or reading PDFs.",
        body=("STEP 1: enumerate fields with scripts/list.py. "
              "STEP 2: set values. STEP 3: flatten. " * 8),   # a long procedure
        files={"scripts/list.py": "print('fields...')"},
        triggers=("pdf", "form"),
    ))
    reg.add(Skill(
        "xlsx-reports",
        "Build Excel spreadsheets and pivot tables. Use for .xlsx deliverables.",
        body=("Create a workbook, add sheets, write a pivot, apply formats. " * 8),
        triggers=("excel", "xlsx", "spreadsheet"),
    ))
    reg.add(Skill(
        "brand-style",
        "Apply the company slide/design house style. Use when building decks.",
        body=("Use the cream background, serif display type, terracotta accent. " * 8),
        triggers=("slide", "deck", "presentation"),
    ))
    return reg


# --- Demos ------------------------------------------------------------------

def demo_menu_is_small() -> None:
    print("Demo 1: Level-1 menu is just names + descriptions (always in context)")
    reg = build_registry()
    menu = reg.menu()
    print("  " + menu.replace("\n", "\n  "))
    assert menu.count("\n") == 2                       # 3 one-line cards
    # The menu is a small fraction of loading everything.
    assert _tokens(menu) < context_naive(reg) // 3


def demo_progressive_loads_only_relevant() -> None:
    print("Demo 2: a PDF task loads only the pdf-forms body")
    reg = build_registry()
    used, loaded = context_progressive(reg, "please fill this pdf form")
    print(f"  loaded skills: {loaded}")
    assert loaded == ["pdf-forms"]                     # not xlsx, not brand-style


def demo_context_savings_scale() -> None:
    print("Demo 3: progressive context stays small as the skill library grows")
    reg = build_registry()
    naive = context_naive(reg)
    prog, _ = context_progressive(reg, "make an excel spreadsheet")
    print(f"  naive (all bodies always): {naive}   progressive (menu+match): {prog}")
    assert prog < naive                                # big saving, and...
    # ...adding MORE unrelated skills barely moves progressive cost (only +1 card).
    reg.add(Skill("audio", "Edit audio.", body="X" * 500, triggers=("audio",)))
    prog2, _ = context_progressive(reg, "make an excel spreadsheet")
    assert prog2 - prog < 100                           # ~one extra menu line only


def demo_level3_files_on_demand() -> None:
    print("Demo 4: Level-3 bundled files open only when a step needs them")
    reg = build_registry()
    pdf = reg.match("read this pdf")[0]
    script = reg.open_file(pdf, "scripts/list.py")
    print(f"  opened scripts/list.py -> {script!r}")
    assert "fields" in script


def demo_composable() -> None:
    print("Demo 5: skills compose — a deck-from-spreadsheet task matches two")
    reg = build_registry()
    matched = [s.name for s in reg.match("build a slide deck from the spreadsheet")]
    print(f"  matched: {matched}")
    assert set(matched) == {"xlsx-reports", "brand-style"}


def main() -> None:
    demo_menu_is_small()
    print()
    demo_progressive_loads_only_relevant()
    print()
    demo_context_savings_scale()
    print()
    demo_level3_files_on_demand()
    print()
    demo_composable()
    print("\nAll skills / progressive-disclosure demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - A SKILL is a folder with a SKILL.md (frontmatter: name + description, then a
#   body of procedure) plus optional bundled files/scripts. It's reusable,
#   file-based EXPERTISE — the how-to for a task, loaded on demand.
# - PROGRESSIVE DISCLOSURE loads in levels: L1 = every skill's name+description
#   (always in context, the "menu"); L2 = the full body of a MATCHED skill
#   (on demand); L3 = bundled files/scripts opened only when a step needs them.
# - The win: the ALWAYS-loaded surface stays tiny and roughly CONSTANT no matter
#   how many skills exist (Demo 3) — you can ship 50 skills and only the one or
#   two relevant procedures ever enter the context window.
# - Same lazy-loading principle as MCP tool discovery (Day 11) and tool-search:
#   keep the fixed context small; pull detail in just-in-time.
# - Distinctions to state: TOOL = a callable capability; MCP = the protocol that
#   delivers tools; PROMPT = instructions for one conversation; SKILL = on-demand,
#   file-based, COMPOSABLE expertise reused across many tasks (Demo 5).
# - Skills are model-agnostic — just files the harness surfaces — which is why
#   they port across agents (CLI, IDE, managed) unchanged.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Anthropic Engineering — "Equipping agents for the real world with Agent
#   Skills" — SKILL.md, progressive disclosure, composability —
#   https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills
# - Anthropic — "Agent Skills overview" (the folder/SKILL.md format + loading) —
#   https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview
# =============================================================================
