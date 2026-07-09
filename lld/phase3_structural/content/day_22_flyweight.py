"""
=============================================================================
MODULE 3.6: Flyweight Pattern
=============================================================================

INTENT: Use sharing to support large numbers of fine-grained objects
        efficiently. Minimize memory usage by sharing common data between
        similar objects.

ANALOGY: A font renderer — instead of storing "font=Arial, size=12" for
         every character, store it once and share it among all characters
         that use that font.

WHEN TO USE:
  - Application creates a HUGE number of similar objects
  - Most of the object state can be SHARED (intrinsic state)
  - Only a small portion varies per instance (extrinsic state)

=============================================================================
1. THE KEY CONCEPT — Intrinsic vs Extrinsic State
=============================================================================

INTRINSIC STATE: Shared, stored inside the flyweight object.
  - Character glyph shape, font family, color
  - Game texture, sprite image, particle type

EXTRINSIC STATE: Unique per context, stored OUTSIDE the flyweight.
  - Character position on screen
  - Game object x, y coordinates
  - Particle velocity, lifetime

=============================================================================
2. CLASSIC FLYWEIGHT — Tree Rendering
=============================================================================
"""


class TreeType:
    """Flyweight: intrinsic state (shared between many trees)."""
    def __init__(self, name: str, color: str, texture: str):
        self.name = name
        self.color = color
        self.texture = texture

    def render(self, x: int, y: int):
        return f"  🌳 {self.name}({self.color}) at ({x},{y})"


class TreeTypeFactory:
    """Flyweight Factory: ensures sharing."""
    _cache: dict[str, TreeType] = {}

    @classmethod
    def get(cls, name: str, color: str, texture: str) -> TreeType:
        key = f"{name}_{color}_{texture}"
        if key not in cls._cache:
            cls._cache[key] = TreeType(name, color, texture)
        return cls._cache[key]

    @classmethod
    def count(cls) -> int:
        return len(cls._cache)


class Tree:
    """Context: extrinsic state (unique per tree)."""
    def __init__(self, x: int, y: int, tree_type: TreeType):
        self.x = x        # extrinsic
        self.y = y        # extrinsic
        self.type = tree_type   # flyweight (shared)

    def render(self):
        return self.type.render(self.x, self.y)


class Forest:
    def __init__(self):
        self._trees: list[Tree] = []

    def plant(self, x, y, name, color, texture):
        tree_type = TreeTypeFactory.get(name, color, texture)
        self._trees.append(Tree(x, y, tree_type))

    def render(self):
        return [t.render() for t in self._trees]


"""
1 million trees but only 5 tree types → 5 TreeType objects shared!

Without Flyweight: 1,000,000 × (name + color + texture) = huge memory
With Flyweight:    5 × (name + color + texture) + 1,000,000 × (x, y, ref) = small


=============================================================================
3. PYTHON'S BUILT-IN FLYWEIGHTS
=============================================================================

Python already uses flyweight internally:

  - Small integers (-5 to 256) are cached and shared
  - String interning: short strings are cached
  - True, False, None are singletons
"""

a = 42
b = 42
print(f"a is b: {a is b}")  # True — same object! (flyweight)

s1 = "hello"
s2 = "hello"
print(f"s1 is s2: {s1 is s2}")  # True — string interning (flyweight)

"""
functools.lru_cache is also a flyweight for function results:
"""

import functools


@functools.lru_cache(maxsize=128)
def get_font(family: str, size: int, bold: bool):
    """Returns cached font object — flyweight!"""
    return {"family": family, "size": size, "bold": bold}


"""
=============================================================================
4. PYTHON __slots__ — Memory-Efficient Objects
=============================================================================

__slots__ is Python's tool for reducing per-object memory overhead:

WHY DO WE NEED THIS?
Every ordinary Python instance keeps its attributes in a per-instance __dict__ —
a little hash table that costs ~100+ bytes just to hold three small fields.
You never notice it for a handful of objects, but Flyweight exists precisely for
the case where you have MILLIONS of them (particles, grid cells, tree
instances), and there that __dict__ overhead, paid a million times over, is what
actually dominates your memory footprint. __slots__ lets you declare the fixed
attribute names up front so Python packs them into a compact C-level layout with
no per-instance dict — you trade the freedom to tack on arbitrary attributes for
a large memory win. The ParticleRegular vs ParticleSlotted pair below is the
same three fields, once with that hidden dict and once without it.
"""

import sys


class ParticleRegular:
    def __init__(self, x, y, color):
        self.x = x
        self.y = y
        self.color = color


class ParticleSlotted:
    __slots__ = ("x", "y", "color")

    def __init__(self, x, y, color):
        self.x = x
        self.y = y
        self.color = color


"""
=============================================================================
5. REAL-WORLD: Text Editor Character Rendering
=============================================================================
"""


class CharacterStyle:
    """Flyweight: shared style information."""
    _cache: dict[tuple, "CharacterStyle"] = {}

    def __new__(cls, font: str, size: int, bold: bool, color: str):
        key = (font, size, bold, color)
        if key not in cls._cache:
            instance = super().__new__(cls)
            instance.font = font
            instance.size = size
            instance.bold = bold
            instance.color = color
            cls._cache[key] = instance
        return cls._cache[key]

    def render(self, char: str, position: int) -> str:
        style = f"{'**' if self.bold else ''}{self.font} {self.size}pt"
        return f"  '{char}' at pos {position} [{style}, {self.color}]"

    @classmethod
    def cache_size(cls):
        return len(cls._cache)


class TextDocument:
    def __init__(self):
        self._chars: list[tuple[str, int, CharacterStyle]] = []

    def add_char(self, char: str, position: int, font="Arial", size=12, bold=False, color="black"):
        style = CharacterStyle(font, size, bold, color)
        self._chars.append((char, position, style))

    def render(self):
        return [style.render(char, pos) for char, pos, style in self._chars]


"""
=============================================================================
6. WHEN TO USE FLYWEIGHT
=============================================================================

USE when:
  ✅ Application uses a large number of objects
  ✅ Storage costs are high because of the sheer quantity
  ✅ Most object state can be made extrinsic
  ✅ Many groups of objects can be replaced by fewer shared objects
  ✅ Application doesn't depend on object identity

DON'T USE when:
  ❌ Few objects (overhead of factory isn't worth it)
  ❌ Most state is extrinsic (nothing meaningful to share)
  ❌ Objects need unique identity (shared objects break === checks)


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Flyweight shares intrinsic state among many objects
2. Extrinsic state is stored outside (passed as parameters)
3. Flyweight Factory ensures instances are shared (cache/pool)
4. Python built-ins: int caching, string interning, lru_cache
5. __slots__ reduces per-object memory overhead
6. Use for game entities, text rendering, particle systems, caches
"""

if __name__ == "__main__":
    print("=== Forest (Flyweight Trees) ===")
    forest = Forest()
    import random
    for _ in range(20):
        forest.plant(
            random.randint(0, 100),
            random.randint(0, 100),
            random.choice(["Oak", "Pine", "Maple"]),
            random.choice(["green", "dark_green"]),
            "standard",
        )
    for line in forest.render()[:5]:
        print(line)
    print(f"  ... ({len(forest._trees)} trees, {TreeTypeFactory.count()} unique types)")

    print("\n=== Text Document (Flyweight Styles) ===")
    doc = TextDocument()
    for i, char in enumerate("Hello World"):
        bold = char.isupper()
        doc.add_char(char, i, font="Arial", size=12, bold=bold, color="black")
    for line in doc.render():
        print(line)
    print(f"  Styles cached: {CharacterStyle.cache_size()}")

    print("\n=== Memory: Regular vs Slotted ===")
    r = ParticleRegular(1, 2, "red")
    s = ParticleSlotted(1, 2, "red")
    print(f"  Regular: {sys.getsizeof(r)} bytes + __dict__")
    print(f"  Slotted: {sys.getsizeof(s)} bytes")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Flyweight: sharing intrinsic state to fit more
#   objects in memory
#   https://refactoring.guru/design-patterns/flyweight
# - SourceMaking -- Flyweight: intrinsic vs extrinsic state
#   https://sourcemaking.com/design_patterns/flyweight
# - GoF, "Design Patterns" -- Flyweight (Structural)
# =============================================================================
