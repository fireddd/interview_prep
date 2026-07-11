"""
Exercise — Day 12: Skills & Progressive Disclosure

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
A skill is a folder with a SKILL.md (name + description + a body) plus optional
bundled files. With 50 skills you cannot paste 50 bodies into every prompt.
Progressive disclosure loads in three LEVELS. Build a loader that proves the
key property: the ALWAYS-LOADED surface (L1) is only names + descriptions, so it
stays ~constant as you add skills; a matched skill's body (L2) loads on demand;
and its bundled files (L3) open only when asked.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What is a skill, physically?
Q2. Name the three levels of progressive disclosure and what each contains.
Q3. Why does progressive disclosure matter — what stays ~constant?
Q4. Skill vs tool vs prompt vs MCP?
Q5. Where does the same lazy-loading principle appear elsewhere in this phase?

--- ANSWERS ---
A1. A folder with a SKILL.md (frontmatter: name + description, then a body of
    procedure) plus optional bundled files/scripts. File-based, reusable
    EXPERTISE.
A2. L1 = every skill's name + description, always in context (the "menu"); L2 =
    the full body of a MATCHED skill, on demand; L3 = bundled files/scripts,
    opened only when a step needs them.
A3. The always-loaded surface stays tiny and ~constant no matter how many skills
    exist — ship 50 skills and only the relevant procedure enters context.
A4. Tool = a callable capability; MCP = the protocol delivering tools; prompt =
    instructions for one conversation; skill = on-demand, file-based, composable
    expertise reused across many tasks.
A5. MCP tool discovery (list_tools) and tool-search — load names first, bodies
    on demand.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
A skill is a dict: {"name", "description", "body", "files": {fname: content}}.
Implement SkillLoader:
  - add_skill(skill): register it.
  - menu(): the L1 always-loaded surface — a list of (name, description) ONLY.
    It must NOT include bodies or files.
  - menu_size(): total characters across the menu's names + descriptions
    (a proxy for tokens). Adding skills grows it only by their name+description.
  - load_body(name): L2 — return the matched skill's body (KeyError if absent).
  - open_file(name, fname): L3 — return a bundled file's content on demand.
"""

from __future__ import annotations

from typing import Dict, List, Tuple


class SkillLoader:
    def __init__(self) -> None:
        # TODO(you): store skills by name
        raise NotImplementedError

    def add_skill(self, skill: dict) -> None:
        raise NotImplementedError

    def menu(self) -> List[Tuple[str, str]]:
        # TODO(you): names + descriptions ONLY (no bodies, no files)
        raise NotImplementedError

    def menu_size(self) -> int:
        raise NotImplementedError

    def load_body(self, name: str) -> str:
        raise NotImplementedError

    def open_file(self, name: str, fname: str) -> str:
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefSkillLoader:
    def __init__(self) -> None:
        self._skills: Dict[str, dict] = {}

    def add_skill(self, skill):
        self._skills[skill["name"]] = skill

    def menu(self):
        return [(s["name"], s["description"]) for s in self._skills.values()]

    def menu_size(self):
        return sum(len(n) + len(d) for n, d in self.menu())

    def load_body(self, name):
        return self._skills[name]["body"]

    def open_file(self, name, fname):
        return self._skills[name]["files"][fname]


# =============================================================================
# TESTS
# =============================================================================

def _make_skill(n, huge_body_kb=1):
    return {
        "name": f"skill-{n}",
        "description": f"does task {n}",         # short, fixed-length-ish
        "body": "X" * (huge_body_kb * 1024),     # deliberately large body
        "files": {"ref.md": "Y" * 4096},         # bundled L3 file
    }


def tests() -> None:
    loader = _RefSkillLoader()
    loader.add_skill(_make_skill(1))
    size_after_1 = loader.menu_size()

    # add 49 more skills, each with a 1KB body + 4KB bundled file
    for i in range(2, 51):
        loader.add_skill(_make_skill(i))
    size_after_50 = loader.menu_size()

    # L1 menu holds names + descriptions ONLY — never bodies/files
    menu = loader.menu()
    assert len(menu) == 50
    for name, desc in menu:
        assert "X" not in desc and "Y" not in desc      # no body/file leakage

    # Always-loaded surface grows only ~linearly in tiny name+desc, NOT in the
    # huge bodies. 50 skills add ~50 short entries, far below 50 * 1KB bodies.
    per_skill = (size_after_50 - size_after_1) / 49
    assert per_skill < 40                    # a few dozen chars per skill
    assert size_after_50 < 50 * 100          # << the 50 * 1024 of bodies alone

    # L2: a matched skill's body loads on demand
    body = loader.load_body("skill-7")
    assert body == "X" * 1024
    assert len(body) == 1024

    # L3: a bundled file opens only when asked
    assert loader.open_file("skill-7", "ref.md") == "Y" * 4096

    # unknown skill -> KeyError
    missing = False
    try:
        loader.load_body("skill-999")
    except KeyError:
        missing = True
    assert missing is True


if __name__ == "__main__":
    tests()
    print("All tests passed.")
