"""
Module 3.6: Flyweight Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Flyweight pattern optimize?
# A) Speed
# B) Memory usage by sharing common state between objects
# C) Network bandwidth
# D) Disk space

# Q2: What is "intrinsic state" in Flyweight?
# A) State that changes per object
# B) Shared, immutable state stored in the flyweight
# C) Private state
# D) Global state

# Q3: What Python tools can achieve similar effects to Flyweight?
# A) Only classes
# B) __slots__, functools.lru_cache, interning
# C) Only decorators
# D) Only generators

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Flyweight shares state to save memory
# Q2: B — Intrinsic state is shared and immutable
# Q3: B — __slots__, lru_cache, and interning are Pythonic alternatives


# ============================================================================
# EXERCISE 1: Text Editor Character Flyweight
# ============================================================================
# Task: Build a text editor where:
#   - Each character has a glyph (font, size, color) — shared (flyweight)
#   - Each character has position (row, col) — unique (extrinsic)
#   - CharacterFactory returns cached glyphs
#   - Show memory savings

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

class CharacterGlyph:
    __slots__ = ("font", "size", "color")

    def __init__(self, font, size, color):
        self.font = font
        self.size = size
        self.color = color

    def render(self, char, row, col):
        return f"'{char}' at ({row},{col}) [{self.font} {self.size}pt {self.color}]"


class GlyphFactory:
    def __init__(self):
        self._glyphs = {}

    def get_glyph(self, font, size, color):
        key = (font, size, color)
        if key not in self._glyphs:
            self._glyphs[key] = CharacterGlyph(font, size, color)
        return self._glyphs[key]

    @property
    def glyph_count(self):
        return len(self._glyphs)


class Character:
    __slots__ = ("char", "row", "col", "glyph")

    def __init__(self, char, row, col, glyph):
        self.char = char
        self.row = row
        self.col = col
        self.glyph = glyph

    def render(self):
        return self.glyph.render(self.char, self.row, self.col)


# ============================================================================
# EXERCISE 2: Game Tree/Forest Flyweight
# ============================================================================
# Task: A forest has thousands of trees, but only a few tree types.
#   - TreeType (flyweight): name, color, texture
#   - Tree (context): x, y, tree_type
#   - TreeFactory caches tree types
#   - Show that many trees share few type objects

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class TreeType:
    __slots__ = ("name", "color", "texture")

    def __init__(self, name, color, texture):
        self.name = name
        self.color = color
        self.texture = texture

    def render(self, x, y):
        return f"{self.name} at ({x},{y}) [{self.color}, {self.texture}]"


class TreeFactory:
    _types = {}

    @classmethod
    def get_tree_type(cls, name, color, texture):
        key = (name, color, texture)
        if key not in cls._types:
            cls._types[key] = TreeType(name, color, texture)
        return cls._types[key]

    @classmethod
    def type_count(cls):
        return len(cls._types)


class Tree:
    __slots__ = ("x", "y", "tree_type")

    def __init__(self, x, y, tree_type):
        self.x = x
        self.y = y
        self.tree_type = tree_type

    def render(self):
        return self.tree_type.render(self.x, self.y)


class Forest:
    def __init__(self):
        self._trees = []

    def plant_tree(self, x, y, name, color, texture):
        tree_type = TreeFactory.get_tree_type(name, color, texture)
        self._trees.append(Tree(x, y, tree_type))

    def render(self):
        for tree in self._trees:
            print(f"  {tree.render()}")

    @property
    def tree_count(self):
        return len(self._trees)


def _verify():
    # Exercise 1: identical glyph descriptors share ONE flyweight instance
    f = GlyphFactory()
    g1 = f.get_glyph("Arial", 12, "black")
    g2 = f.get_glyph("Arial", 12, "black")
    assert g1 is g2, "same descriptor must return the shared glyph"
    f.get_glyph("Courier", 12, "black")
    assert f.glyph_count == 2
    # "Hello World": Arial for uppercase, Courier otherwise -> exactly 2 glyphs
    f2 = GlyphFactory()
    chars = []
    for i, ch in enumerate("Hello World"):
        font = "Arial" if ch.isupper() else "Courier"
        chars.append(Character(ch, 0, i, f2.get_glyph(font, 12, "black")))
    assert f2.glyph_count == 2
    assert len(chars) == 11
    # extrinsic state (position) lives on the context, not the shared glyph
    assert chars[0].char == "H" and chars[0].col == 0

    # Exercise 2: thousands of trees share a handful of type flyweights
    forest = Forest()
    for i in range(100):
        forest.plant_tree(i, i, "Oak", "green", "rough_bark")
    assert forest.tree_count == 100
    t1 = TreeFactory.get_tree_type("Oak", "green", "rough_bark")
    t2 = TreeFactory.get_tree_type("Oak", "green", "rough_bark")
    assert t1 is t2, "same tree type descriptor must be shared"


if __name__ == "__main__":
    print("=== Exercise 1: Text Editor Flyweight ===")
    factory = GlyphFactory()
    text = "Hello World"
    characters = []
    for i, ch in enumerate(text):
        font = "Arial" if ch.isupper() else "Courier"
        glyph = factory.get_glyph(font, 12, "black")
        characters.append(Character(ch, 0, i, glyph))

    for c in characters[:5]:
        print(f"  {c.render()}")
    print(f"  ... ({len(characters)} chars, only {factory.glyph_count} glyphs)")

    print("\n=== Exercise 2: Forest Flyweight ===")
    import random
    random.seed(42)

    forest = Forest()
    tree_configs = [
        ("Oak", "green", "rough_bark"),
        ("Pine", "dark_green", "needle_texture"),
        ("Birch", "light_green", "white_bark"),
    ]
    for _ in range(1000):
        name, color, texture = random.choice(tree_configs)
        forest.plant_tree(random.randint(0, 500), random.randint(0, 500), name, color, texture)

    forest.render()  # Shows first few
    print(f"\n  Trees planted: {forest.tree_count}")
    print(f"  Tree types created: {TreeFactory.type_count()}")
    print(f"  Memory saved: {forest.tree_count - TreeFactory.type_count()} shared type objects")

    _verify()
    print("\n[OK] exercise_day_22.py verification passed")
