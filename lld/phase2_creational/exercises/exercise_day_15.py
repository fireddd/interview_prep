"""
Module 2.4: Prototype Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What is the Prototype pattern used for?
# A) Creating singletons
# B) Creating new objects by cloning existing ones
# C) Building objects step by step
# D) Creating families of objects

# Q2: In Python, which module provides cloning functionality?
# A) clone
# B) copy (copy.copy and copy.deepcopy)
# C) prototype
# D) pickle

# Q3: What is the difference between shallow and deep copy?
# A) They are the same
# B) Shallow copies nested objects by reference; deep copies recursively
# C) Deep copy is always faster
# D) Shallow copy copies nothing

# Q4: When would you implement __copy__ and __deepcopy__?
# A) Always
# B) When you need custom cloning behavior (e.g., skip certain attributes)
# C) Never, use default behavior
# D) Only for metaclasses

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Prototype creates new objects by cloning
# Q2: B — copy module provides copy and deepcopy
# Q3: B — Shallow copies references; deep copies recursively
# Q4: B — When default cloning behavior needs customization


# ============================================================================
# EXERCISE 1: Document Template System
# ============================================================================
# Task: Create a document template system:
#   - DocumentTemplate has title, sections (list of dicts), metadata (dict)
#   - clone() creates a deep copy that can be modified independently
#   - Create templates for "report", "proposal", "invoice"
#   - Show that cloned documents are independent

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
import copy


class DocumentTemplate:
    def __init__(self, title, sections=None, metadata=None):
        self.title = title
        self.sections = sections or []
        self.metadata = metadata or {}

    def clone(self):
        return copy.deepcopy(self)

    def add_section(self, name, content):
        self.sections.append({"name": name, "content": content})

    def __repr__(self):
        section_names = [s["name"] for s in self.sections]
        return f"Document('{self.title}', sections={section_names}, meta={self.metadata})"


TEMPLATES = {
    "report": DocumentTemplate(
        "Untitled Report",
        [
            {"name": "Summary", "content": ""},
            {"name": "Analysis", "content": ""},
            {"name": "Conclusion", "content": ""},
        ],
        {"type": "report", "version": "1.0"},
    ),
    "proposal": DocumentTemplate(
        "Untitled Proposal",
        [
            {"name": "Overview", "content": ""},
            {"name": "Objectives", "content": ""},
            {"name": "Budget", "content": ""},
            {"name": "Timeline", "content": ""},
        ],
        {"type": "proposal", "version": "1.0"},
    ),
    "invoice": DocumentTemplate(
        "Invoice #000",
        [
            {"name": "Items", "content": ""},
            {"name": "Total", "content": ""},
        ],
        {"type": "invoice", "currency": "USD"},
    ),
}


def create_from_template(template_name):
    template = TEMPLATES.get(template_name)
    if not template:
        raise ValueError(f"Unknown template: {template_name}")
    return template.clone()


# ============================================================================
# EXERCISE 2: Game Entity Cloning with Custom __copy__/__deepcopy__
# ============================================================================
# Task: Create a GameEntity with:
#   - position (mutable list [x, y])
#   - health, name
#   - _id (unique, should NOT be cloned — generate new one)
#   - Implement __copy__ (shallow) and __deepcopy__ (deep)
#   - __copy__ shares the position list, __deepcopy__ creates new position

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
import uuid


class GameEntity:
    def __init__(self, name, health, position=None):
        self.name = name
        self.health = health
        self.position = position or [0, 0]
        self._id = str(uuid.uuid4())[:8]

    def __copy__(self):
        new_entity = GameEntity.__new__(GameEntity)
        new_entity.name = self.name
        new_entity.health = self.health
        new_entity.position = self.position
        new_entity._id = str(uuid.uuid4())[:8]
        return new_entity

    def __deepcopy__(self, memo):
        new_entity = GameEntity.__new__(GameEntity)
        new_entity.name = self.name
        new_entity.health = self.health
        new_entity.position = copy.deepcopy(self.position, memo)
        new_entity._id = str(uuid.uuid4())[:8]
        return new_entity

    def __repr__(self):
        return f"Entity(id={self._id}, name='{self.name}', hp={self.health}, pos={self.position})"


# ============================================================================
# EXERCISE 3: Prototype Registry
# ============================================================================
# Task: Create a PrototypeRegistry that:
#   - Stores named prototypes
#   - Creates new instances by cloning prototypes
#   - register(name, prototype) to add prototypes
#   - create(name, **overrides) to clone and apply overrides

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================

class PrototypeRegistry:
    def __init__(self):
        self._prototypes = {}

    def register(self, name, prototype):
        self._prototypes[name] = prototype

    def create(self, key, **overrides):
        prototype = self._prototypes.get(key)
        if not prototype:
            raise ValueError(f"Unknown prototype: {key}")
        clone = copy.deepcopy(prototype)
        for key, value in overrides.items():
            setattr(clone, key, value)
        return clone

    def available(self):
        return list(self._prototypes.keys())


def _verify():
    """Self-verifying asserts of the reference solution's actual behavior."""
    # Exercise 1: cloned templates are deep-independent
    r1 = create_from_template("report")
    r2 = create_from_template("report")
    assert r1 is not r2 and r1.sections is not r2.sections
    r1.sections[0]["content"] = "changed"
    assert r2.sections[0]["content"] == ""
    assert r1 is not TEMPLATES["report"]  # never hand out the prototype itself
    assert TEMPLATES["report"].sections[0]["content"] == ""  # prototype untouched
    assert [s["name"] for s in create_from_template("proposal").sections] == [
        "Overview", "Objectives", "Budget", "Timeline",
    ]
    try:
        create_from_template("nope")
        assert False, "expected ValueError for unknown template"
    except ValueError:
        pass

    # Exercise 2: __copy__ shares position, __deepcopy__ is independent, id is fresh
    orig = GameEntity("Hero", 100, [1, 2])
    shallow = copy.copy(orig)
    deep = copy.deepcopy(orig)
    assert shallow.position is orig.position       # shallow shares the list
    assert deep.position is not orig.position       # deep copies the list
    orig.position[0] = 99
    assert shallow.position[0] == 99
    assert deep.position[0] == 1
    assert orig._id != shallow._id and orig._id != deep._id and shallow._id != deep._id
    assert shallow.name == orig.name and deep.health == orig.health

    # Exercise 3: prototype registry clones and applies overrides
    reg = PrototypeRegistry()
    reg.register("warrior", GameEntity("Warrior", 100, [0, 0]))
    p = reg.create("warrior", name="Conan", health=150)
    assert (p.name, p.health) == ("Conan", 150)
    assert reg._prototypes["warrior"].name == "Warrior"  # prototype not mutated
    assert reg.available() == ["warrior"]
    try:
        reg.create("ghost")
        assert False, "expected ValueError for unknown prototype"
    except ValueError:
        pass


if __name__ == "__main__":
    print("=== Exercise 1: Document Templates ===")
    report1 = create_from_template("report")
    report1.title = "Q4 Sales Report"
    report1.sections[0]["content"] = "Sales increased by 20%"

    report2 = create_from_template("report")
    report2.title = "Annual Review"

    print(f"Report 1: {report1}")
    print(f"Report 2: {report2}")
    print(f"Independent? {report1.title != report2.title}")

    print("\n=== Exercise 2: Game Entity Cloning ===")
    original = GameEntity("Warrior", 100, [5, 10])

    shallow = copy.copy(original)
    deep = copy.deepcopy(original)

    original.position[0] = 99

    print(f"Original:  {original}")
    print(f"Shallow:   {shallow} (shares position: {shallow.position[0] == 99})")
    print(f"Deep:      {deep} (independent position: {deep.position[0] == 5})")
    print(f"All have unique IDs: {original._id != shallow._id != deep._id}")

    print("\n=== Exercise 3: Prototype Registry ===")
    registry = PrototypeRegistry()
    registry.register("warrior", GameEntity("Warrior", 100, [0, 0]))
    registry.register("mage", GameEntity("Mage", 60, [0, 0]))
    registry.register("archer", GameEntity("Archer", 80, [0, 0]))

    player1 = registry.create("warrior", name="Conan", position=[10, 20])
    player2 = registry.create("mage", name="Gandalf", health=120)

    print(f"Available: {registry.available()}")
    print(f"Player 1: {player1}")
    print(f"Player 2: {player2}")

    _verify()
    print("[OK] exercise_day_15.py verification passed")
