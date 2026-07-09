"""
=============================================================================
MODULE 2.4: Prototype Pattern
=============================================================================

INTENT: Specify the kinds of objects to create using a prototypical instance,
        and create new objects by copying (cloning) this prototype.

WHEN TO USE:
  - Creating an object is expensive (DB queries, API calls, complex init)
  - You need many objects with slight variations
  - You want to avoid complex factory hierarchies

=============================================================================
1. THE CONCEPT
=============================================================================

Instead of creating objects from scratch:
  new_obj = SomeClass(tons_of_params)

Clone an existing object and modify it:
  new_obj = existing_obj.clone()
  new_obj.color = "red"

Python has built-in support: copy.copy() and copy.deepcopy()

=============================================================================
2. SHALLOW vs DEEP COPY — Critical Distinction
=============================================================================
"""

import copy


class Address:
    def __init__(self, street, city):
        self.street = street
        self.city = city

    def __repr__(self):
        return f"Address({self.street!r}, {self.city!r})"


class Person:
    def __init__(self, name, age, address):
        self.name = name
        self.age = age
        self.address = address   # mutable nested object!

    def __repr__(self):
        return f"Person({self.name!r}, {self.age}, {self.address})"


original = Person("Alice", 30, Address("123 Main", "NYC"))

# --- SHALLOW COPY ---
shallow = copy.copy(original)
shallow.name = "Bob"              # independent (str is immutable)
shallow.address.city = "LA"       # ⚠️ SHARED — changes original too!
# original.address.city → "LA"  ← UNEXPECTED!

# --- DEEP COPY ---
original2 = Person("Alice", 30, Address("123 Main", "NYC"))
deep = copy.deepcopy(original2)
deep.name = "Charlie"
deep.address.city = "SF"
# original2.address.city → "NYC"  ← Original unchanged ✓


"""
RULES:
  - copy.copy()     → shallow: copies the object, shares nested refs
  - copy.deepcopy() → deep: recursively copies everything
  - For Prototype, you almost always want DEEP COPY
  - Immutable objects (str, int, tuple) are always safe to share


=============================================================================
3. CUSTOMIZING COPY BEHAVIOR
=============================================================================

Override __copy__ and __deepcopy__ to control cloning:

WHY DO WE NEED THIS?
Plain copy.deepcopy() duplicates EVERY field verbatim — which is often wrong.
In the GameCharacter below, each character carries a unique auto-incremented
id; a naive clone would copy that id too, so you'd have two "different"
characters that collide on identity. You also frequently want field-by-field
control: a SHALLOW clone should SHARE the inventory list (a squad drawing from
one common stash), while a DEEP clone needs its OWN inventory so looting one
copy doesn't mutate the others. Overriding __copy__/__deepcopy__ is Python's
hook to inject that logic — mint a fresh id, deep-copy some fields, share
others — much like Java's clone() lets you fix up a field after super.clone().
The two methods below build exactly that split.
"""


class GameCharacter:
    _id_counter = 0

    def __init__(self, name, health, inventory):
        GameCharacter._id_counter += 1
        self.id = GameCharacter._id_counter
        self.name = name
        self.health = health
        self.inventory = inventory   # list of items

    def __copy__(self):
        """Shallow clone — new id, shared inventory."""
        GameCharacter._id_counter += 1
        clone = GameCharacter.__new__(GameCharacter)
        clone.id = GameCharacter._id_counter
        clone.name = self.name
        clone.health = self.health
        clone.inventory = self.inventory   # shared!
        return clone

    def __deepcopy__(self, memo):
        """Deep clone — new id, independent inventory."""
        GameCharacter._id_counter += 1
        clone = GameCharacter.__new__(GameCharacter)
        memo[id(self)] = clone   # register BEFORE recursing (prevents infinite recursion on cycles)
        clone.id = GameCharacter._id_counter
        clone.name = copy.deepcopy(self.name, memo)
        clone.health = self.health
        clone.inventory = copy.deepcopy(self.inventory, memo)
        return clone

    def __repr__(self):
        return f"Character(id={self.id}, name={self.name!r}, hp={self.health}, inv={self.inventory})"


"""
=============================================================================
4. PROTOTYPE REGISTRY
=============================================================================

Store pre-configured prototypes and clone them on demand:
"""


class ShapePrototype:
    _prototypes: dict[str, "ShapePrototype"] = {}

    def __init__(self, shape_type, color, size):
        self.shape_type = shape_type
        self.color = color
        self.size = size

    def clone(self) -> "ShapePrototype":
        return copy.deepcopy(self)

    @classmethod
    def register(cls, name, prototype):
        cls._prototypes[name] = prototype

    @classmethod
    def create(cls, name, **overrides) -> "ShapePrototype":
        if name not in cls._prototypes:
            raise ValueError(f"Unknown prototype: {name}")
        obj = cls._prototypes[name].clone()
        for key, value in overrides.items():
            setattr(obj, key, value)
        return obj

    def __repr__(self):
        return f"Shape({self.shape_type}, {self.color}, size={self.size})"


ShapePrototype.register("red_circle", ShapePrototype("circle", "red", 10))
ShapePrototype.register("blue_square", ShapePrototype("square", "blue", 20))


"""
=============================================================================
5. PYTHON-SPECIFIC: dataclasses.replace()
=============================================================================

For dataclasses, Python provides replace() — like cloning with overrides:
"""

from dataclasses import dataclass, replace


@dataclass
class ServerConfig:
    host: str
    port: int
    workers: int = 4
    debug: bool = False


# Create a base config
base_config = ServerConfig(host="api.example.com", port=443)

# "Clone" with modifications:
dev_config = replace(base_config, port=8080, debug=True)
staging_config = replace(base_config, host="staging.example.com")

# base_config  → ServerConfig(host='api.example.com', port=443, workers=4, debug=False)
# dev_config   → ServerConfig(host='api.example.com', port=8080, workers=4, debug=True)
# staging_config → ServerConfig(host='staging.example.com', port=443, workers=4, debug=False)


"""
dataclasses.replace() is the MOST PYTHONIC prototype approach for data objects.


=============================================================================
6. WHEN TO USE PROTOTYPE
=============================================================================

USE when:
  ✅ Object creation is expensive and cloning is cheaper
  ✅ You need many variations of a base object
  ✅ Objects come from a database/API and you want local copies
  ✅ Game entities: "clone this enemy template 100 times"

DON'T USE when:
  ❌ Objects are cheap to create from scratch
  ❌ No meaningful "base" object to clone from
  ❌ Objects have circular references (deep copy gets complex)

PYTHON TIP: dataclasses.replace() > manual clone for data objects


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Prototype = create by cloning, not by constructing
2. Use copy.deepcopy() for independent copies (not shallow copy!)
3. Customize with __copy__ and __deepcopy__ for special cases
4. Prototype Registry stores pre-configured templates
5. dataclasses.replace() is the Pythonic way for data objects
6. Override __deepcopy__ when you need custom ID generation or selective copying
"""

if __name__ == "__main__":
    print("=== Shallow vs Deep Copy ===")
    o = Person("Alice", 30, Address("123 Main", "NYC"))
    d = copy.deepcopy(o)
    d.name = "Bob"
    d.address.city = "LA"
    print(f"  Original: {o}")
    print(f"  Deep copy: {d}")

    print("\n=== Custom Clone ===")
    warrior = GameCharacter("Warrior", 100, ["sword", "shield"])
    clone1 = copy.deepcopy(warrior)
    clone1.name = "Warrior Clone"
    clone1.inventory.append("potion")
    print(f"  Original: {warrior}")
    print(f"  Clone:    {clone1}")

    print("\n=== Prototype Registry ===")
    s1 = ShapePrototype.create("red_circle", size=50)
    s2 = ShapePrototype.create("blue_square", color="green")
    print(f"  {s1}")
    print(f"  {s2}")

    print("\n=== dataclasses.replace() ===")
    print(f"  Base:    {base_config}")
    print(f"  Dev:     {dev_config}")
    print(f"  Staging: {staging_config}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Prototype: cloning objects through a common
#   clone() interface
#   https://refactoring.guru/design-patterns/prototype
# - Python docs: copy -- copy.copy vs copy.deepcopy and the __copy__/
#   __deepcopy__ hooks that power cloning in Python
#   https://docs.python.org/3/library/copy.html
# - GoF, "Design Patterns" -- Prototype (Creational)
# =============================================================================
