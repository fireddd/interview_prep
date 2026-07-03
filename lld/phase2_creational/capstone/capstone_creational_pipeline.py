"""
=============================================================================
PHASE 2 CAPSTONE: Creational Pipeline — Game Enemy Spawner
=============================================================================

A single, coherent system that integrates ALL FIVE creational patterns from
this phase into a game's enemy-spawning pipeline. The domain: a wave-based
game spawns enemies belonging to different FACTIONS (Undead, Mech). Each
faction has a matched family of parts (unit body + weapon + loot table), a
spawn point decides *which kind* of enemy to make, complex enemies are
assembled step-by-step, elite templates are cloned rather than rebuilt, and a
single global registry holds difficulty + reusable prototypes.

Which pattern does which job (Days 12-16):

  - Factory Method (Day 12): a SpawnPoint creator hierarchy. The base class
    owns the spawn *algorithm* (deploy) but defers "which enemy class" to
    subclasses via the create_enemy() factory method.

  - Abstract Factory (Day 13): a FactionFactory produces a *family* of
    related parts — a body, a weapon, and a loot table — guaranteed to match
    (you never get an Undead body wielding a Mech railgun).

  - Builder (Day 14): a fluent CharacterBuilder assembles a complex Boss
    step-by-step with validation, so we never construct a half-configured,
    invalid enemy.

  - Prototype (Day 15): elite enemies are expensive to configure, so we
    register a fully-built template once and clone (deepcopy) it per spawn,
    applying small per-instance overrides.

  - Singleton (Day 16): a GameConfig holds the one authoritative difficulty
    setting and the prototype registry, shared across the whole pipeline.

Interview framing: "Design a spawner where object creation is decoupled from
usage, families stay consistent, and expensive setup is done once." That
sentence is one instance of each creational pattern stacked together.

Usage:
    python capstone_creational_pipeline.py

Dependencies: Python stdlib only (abc, copy, dataclasses, enum, threading).
"""

from __future__ import annotations

import copy
import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum


# =============================================================================
# SINGLETON (Day 16) — one authoritative game config + prototype registry
# =============================================================================

class GameConfig:
    """Thread-safe singleton holding difficulty and the prototype registry.

    Using double-checked locking (Day 16). One instance is shared by every
    stage of the pipeline, so tuning difficulty in one place changes spawn
    strength everywhere.
    """

    _instance: "GameConfig | None" = None
    _lock = threading.Lock()

    def __new__(cls) -> "GameConfig":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._init_once()
        return cls._instance

    def _init_once(self) -> None:
        self.difficulty = "normal"
        self._health_multiplier = {"easy": 0.75, "normal": 1.0, "hard": 1.5}
        self._prototypes: dict[str, "Character"] = {}

    # --- difficulty ---
    def set_difficulty(self, level: str) -> None:
        if level not in self._health_multiplier:
            raise ValueError(f"Unknown difficulty: {level}")
        self.difficulty = level

    def scale_health(self, base_health: int) -> int:
        return int(base_health * self._health_multiplier[self.difficulty])

    # --- prototype registry (used by the Prototype stage) ---
    def register_prototype(self, name: str, character: "Character") -> None:
        self._prototypes[name] = character

    def clone_prototype(self, name: str, **overrides) -> "Character":
        if name not in self._prototypes:
            raise ValueError(f"No prototype registered as {name!r}")
        clone = copy.deepcopy(self._prototypes[name])   # Prototype (Day 15)
        for key, value in overrides.items():
            setattr(clone, key, value)
        clone.id = Character.next_id()
        return clone


# =============================================================================
# The product being created throughout the pipeline
# =============================================================================

class Faction(Enum):
    UNDEAD = "undead"
    MECH = "mech"


@dataclass
class Character:
    """The enemy every stage ultimately produces."""

    _id_counter = 0

    name: str
    faction: Faction
    health: int
    weapon: str
    loot: list[str] = field(default_factory=list)
    abilities: list[str] = field(default_factory=list)
    id: int = 0

    @classmethod
    def next_id(cls) -> int:
        cls._id_counter += 1
        return cls._id_counter

    def describe(self) -> str:
        ab = f" +[{', '.join(self.abilities)}]" if self.abilities else ""
        return (f"#{self.id} {self.name} ({self.faction.value}) "
                f"hp={self.health} weapon={self.weapon} loot={self.loot}{ab}")


# =============================================================================
# ABSTRACT FACTORY (Day 13) — matched family of parts per faction
# =============================================================================

@dataclass(frozen=True)
class Weapon:
    name: str
    damage: int


@dataclass(frozen=True)
class LootTable:
    drops: tuple[str, ...]


class FactionFactory(ABC):
    """Abstract Factory: creates a *consistent family* — body stats, a weapon,
    and a loot table that all belong to the same faction."""

    faction: Faction

    @abstractmethod
    def create_body(self) -> tuple[str, int]:
        """Return (unit_name, base_health) for this faction."""

    @abstractmethod
    def create_weapon(self) -> Weapon: ...

    @abstractmethod
    def create_loot(self) -> LootTable: ...


class UndeadFactory(FactionFactory):
    faction = Faction.UNDEAD

    def create_body(self) -> tuple[str, int]:
        return ("Skeleton Warrior", 60)

    def create_weapon(self) -> Weapon:
        return Weapon("Rusty Sword", damage=12)

    def create_loot(self) -> LootTable:
        return LootTable(("bone_dust", "cursed_coin"))


class MechFactory(FactionFactory):
    faction = Faction.MECH

    def create_body(self) -> tuple[str, int]:
        return ("Assault Drone", 90)

    def create_weapon(self) -> Weapon:
        return Weapon("Railgun", damage=25)

    def create_loot(self) -> LootTable:
        return LootTable(("scrap_metal", "power_cell"))


_FACTION_FACTORIES: dict[Faction, FactionFactory] = {
    Faction.UNDEAD: UndeadFactory(),
    Faction.MECH: MechFactory(),
}


def assemble_from_family(factory: FactionFactory) -> Character:
    """Use one factory's whole family to build a matched enemy."""
    name, base_health = factory.create_body()
    weapon = factory.create_weapon()
    loot = factory.create_loot()
    cfg = GameConfig()
    return Character(
        name=name,
        faction=factory.faction,
        health=cfg.scale_health(base_health),
        weapon=f"{weapon.name} (dmg {weapon.damage})",
        loot=list(loot.drops),
        id=Character.next_id(),
    )


# =============================================================================
# FACTORY METHOD (Day 12) — a SpawnPoint decides WHICH enemy to make
# =============================================================================

class SpawnPoint(ABC):
    """Creator. deploy() is the fixed spawn *algorithm* (template method that
    relies on the factory method); create_enemy() is deferred to subclasses."""

    def __init__(self, faction: Faction):
        self.faction = faction

    @abstractmethod
    def create_enemy(self) -> Character:
        """Factory Method: subclasses choose the concrete enemy."""

    def deploy(self) -> Character:
        enemy = self.create_enemy()
        # shared post-creation step every spawn point performs
        enemy.abilities.append("aggro")
        return enemy


class GruntSpawnPoint(SpawnPoint):
    """Cheap fodder — reuses the abstract-factory family for its faction."""

    def create_enemy(self) -> Character:
        return assemble_from_family(_FACTION_FACTORIES[self.faction])


class EliteSpawnPoint(SpawnPoint):
    """Elites are pre-configured once and cloned (Prototype) per spawn."""

    def __init__(self, faction: Faction, prototype_name: str):
        super().__init__(faction)
        self.prototype_name = prototype_name

    def create_enemy(self) -> Character:
        cfg = GameConfig()
        # small per-instance variation on the shared template
        return cfg.clone_prototype(self.prototype_name, health=cfg.scale_health(120))


# =============================================================================
# BUILDER (Day 14) — fluent, validated assembly of a complex Boss
# =============================================================================

class CharacterBuilder:
    """Fluent builder with validation. Bosses have many optional parts, so a
    telescoping constructor would be error-prone; the builder makes each step
    explicit and validates invariants in build()."""

    def __init__(self, faction: Faction):
        self._faction = faction
        self._name: str | None = None
        self._health = 0
        self._weapon: str | None = None
        self._loot: list[str] = []
        self._abilities: list[str] = []

    def named(self, name: str) -> "CharacterBuilder":
        self._name = name
        return self

    def with_health(self, health: int) -> "CharacterBuilder":
        self._health = health
        return self

    def wielding(self, weapon: str) -> "CharacterBuilder":
        self._weapon = weapon
        return self

    def drops(self, *items: str) -> "CharacterBuilder":
        self._loot.extend(items)
        return self

    def ability(self, name: str) -> "CharacterBuilder":
        self._abilities.append(name)
        return self

    def build(self) -> Character:
        # validation — refuse to produce an invalid enemy
        if not self._name:
            raise ValueError("Boss must have a name")
        if self._health <= 0:
            raise ValueError("Boss health must be positive")
        if not self._weapon:
            raise ValueError("Boss must have a weapon")
        cfg = GameConfig()
        return Character(
            name=self._name,
            faction=self._faction,
            health=cfg.scale_health(self._health),
            weapon=self._weapon,
            loot=list(self._loot),
            abilities=list(self._abilities),
            id=Character.next_id(),
        )


# =============================================================================
# Wiring: build the elite prototype once and register it (Prototype + Singleton)
# =============================================================================

def register_elite_prototypes() -> None:
    """Configure an expensive elite once, store it in the singleton registry."""
    elite = (CharacterBuilder(Faction.MECH)
             .named("Mech Juggernaut")
             .with_health(120)
             .wielding("Twin Railgun (dmg 50)")
             .drops("scrap_metal", "power_cell", "rare_alloy")
             .ability("shield")
             .ability("overcharge")
             .build())
    GameConfig().register_prototype("mech_elite", elite)


# =============================================================================
# main — demonstrate every pattern with output + asserts
# =============================================================================

def main() -> None:
    print("=" * 68)
    print("  PHASE 2 CAPSTONE: CREATIONAL PIPELINE — ENEMY SPAWNER")
    print("=" * 68)

    # --- Singleton (Day 16) ---
    print("\n[1] Singleton — one shared GameConfig")
    cfg_a = GameConfig()
    cfg_b = GameConfig()
    print(f"  GameConfig() is GameConfig(): {cfg_a is cfg_b}")
    cfg_a.set_difficulty("hard")
    print(f"  difficulty set via cfg_a, read via cfg_b: {cfg_b.difficulty}")
    assert cfg_a is cfg_b
    assert cfg_b.difficulty == "hard"

    # --- Abstract Factory (Day 13) ---
    print("\n[2] Abstract Factory — matched families per faction (hard scaling)")
    undead = assemble_from_family(_FACTION_FACTORIES[Faction.UNDEAD])
    mech = assemble_from_family(_FACTION_FACTORIES[Faction.MECH])
    print(f"  {undead.describe()}")
    print(f"  {mech.describe()}")
    # family consistency: undead loot never contains mech drops
    assert "scrap_metal" not in undead.loot
    assert "bone_dust" in undead.loot
    # hard difficulty scaled base health 60 -> 90 and 90 -> 135
    assert undead.health == 90 and mech.health == 135

    # --- Factory Method (Day 12) ---
    print("\n[3] Factory Method — SpawnPoint.deploy() defers enemy choice")
    grunt_sp = GruntSpawnPoint(Faction.UNDEAD)
    g1 = grunt_sp.deploy()
    print(f"  {g1.describe()}")
    assert g1.faction is Faction.UNDEAD
    assert "aggro" in g1.abilities   # shared deploy() step ran

    # --- Builder (Day 14) ---
    print("\n[4] Builder — fluent, validated boss assembly")
    boss = (CharacterBuilder(Faction.UNDEAD)
            .named("Lich King")
            .with_health(200)
            .wielding("Soul Reaver (dmg 40)")
            .drops("crown_fragment", "cursed_coin")
            .ability("summon_minions")
            .build())
    print(f"  {boss.describe()}")
    assert boss.health == 300   # 200 * 1.5 hard
    assert "summon_minions" in boss.abilities
    # validation rejects a broken boss
    try:
        CharacterBuilder(Faction.MECH).named("Broken").with_health(-5).wielding("x").build()
        raise AssertionError("expected ValueError for negative health")
    except ValueError as e:
        print(f"  validation rejected bad boss: {e}")

    # --- Prototype (Day 15) via EliteSpawnPoint ---
    print("\n[5] Prototype — register elite once, clone per spawn")
    register_elite_prototypes()
    elite_sp = EliteSpawnPoint(Faction.MECH, "mech_elite")
    e1 = elite_sp.deploy()
    e2 = elite_sp.deploy()
    print(f"  {e1.describe()}")
    print(f"  {e2.describe()}")
    # clones are independent objects with distinct ids...
    assert e1 is not e2 and e1.id != e2.id
    # ...but deep-copied mutable state is not shared
    e1.loot.append("unique_drop")
    assert "unique_drop" not in e2.loot
    assert e1.abilities == ["shield", "overcharge", "aggro"]

    print("\n" + "=" * 68)
    print("  KEY TAKEAWAYS")
    print("=" * 68)
    print("  1. Singleton: one GameConfig shared by every stage.")
    print("  2. Abstract Factory: faction families never mix parts.")
    print("  3. Factory Method: SpawnPoint owns the algorithm, defers the type.")
    print("  4. Builder: step-by-step assembly + validation of complex bosses.")
    print("  5. Prototype: configure the elite once, deep-clone per spawn.")
    print("\nAll assertions passed.")


if __name__ == "__main__":
    main()
