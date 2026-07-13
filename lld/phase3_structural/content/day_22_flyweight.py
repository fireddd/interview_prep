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
THE GOTCHA — the shared-flyweight identity trap
=============================================================================

THE MISCONCEPTION:
  "A flyweight is just a normal object I happen to reuse — so I can tweak its
   fields whenever I need to." No. The defining fact of a flyweight is that ONE
   object is shared by many contexts. Mutate it for one context and you've
   mutated it for EVERY context that shares it — silently, at a distance.

WALK THE TRAP (using this file's own `TreeType`):

    oak = TreeTypeFactory.get("Oak", "green", "standard")
    t1 = Tree(0, 0, oak)          # tree in the sunny meadow
    t2 = Tree(50, 50, oak)        # tree deep in the shade
    #   the factory handed BOTH trees the SAME object:
    assert t1.type is t2.type     # True — one shared TreeType

    # "It's autumn for the meadow tree only" — seems local:
    t1.type.color = "orange"

    # ...but t2 was never touched, and yet:
    t2.render()   # 🌳 Oak(orange) at (50,50)   ← shade tree turned orange too!

  You changed one context's flyweight and every context sharing it flipped with
  it. There was no second object to change — `is` was True the whole time. The
  bug shows up far from the line that caused it, which is what makes it vicious.

THE IDENTITY SURPRISE:
  Because the factory returns the SAME instance, `is` behaves in ways that catch
  people out. `TreeTypeFactory.get("Oak","green","standard") is
  TreeTypeFactory.get("Oak","green","standard")` is True — two "different" trees
  test as identical by identity, exactly like Python's own `42 is 42` and
  `"hello" is "hello"` interning (section 3). Great for equality-by-value; a trap
  the instant any code assumes distinct objects have distinct identity, or tries
  to stash per-tree data on the shared flyweight.

THE RESOLUTION — the discipline that makes sharing safe:
  1. INTRINSIC state (the shared part) must be IMMUTABLE. Once a `TreeType` /
     `CharacterStyle` is built, nobody edits it. Freeze it: no setters, and in
     Python lean on `__slots__` with write-through-only construction, or a frozen
     dataclass / read-only properties. If it can't change, sharing it is safe.
  2. EXTRINSIC state (the varying part) is NEVER stored on the flyweight — it's
     PASSED IN per call. Notice `render(self, x, y)` and
     `render(self, char, position)` take position as ARGUMENTS. The flyweight is
     stateless w.r.t. context; the context (`Tree.x`, `Tree.y`) owns what varies.

  The trap and the discipline are two sides of one rule: the only reason you're
  allowed to share is that the shared part can't be mutated. Break immutability
  and you've traded a memory win for a spooky-action-at-a-distance bug.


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
