"""
Phase 4 Capstone: Text-Adventure Game Engine
=============================================
A small but complete dungeon-crawler engine that a player drives with typed
commands ("go east", "take sword", "attack", "undo"). It exists to show the
BEHAVIORAL patterns of Phase 4 working together in one coherent system rather
than in isolated toy demos.

Behavioral patterns integrated (6):
  1. INTERPRETER            — a tiny command DSL: raw text -> ParsedCommand
                              via a tokenizer + grammar (verb + arguments).
  2. CHAIN OF RESPONSIBILITY— parsed input flows through a chain of handlers
                              (meta / movement / item / combat); the first
                              one that can handle it does, else it passes on.
  3. COMMAND                — every world-mutating action is a Command object
                              (Move, Take, Attack, Flee) with execute().
  4. MEMENTO                — the engine snapshots the whole World before each
                              command, giving genuine multi-step undo/redo.
  5. STATE                  — the engine's behavior depends on its mode:
                              Exploring / Combat / GameOver. Each State admits
                              a different set of legal actions.
  6. OBSERVER               — an EventBus broadcasts game events; a QuestLog,
                              an AchievementSystem and a Chronicle subscribe
                              and react independently.
  (STRATEGY appears too: each enemy carries a pluggable attack strategy.)

Usage:
    python capstone_behavioral_workflow.py

Dependencies: Python stdlib only (copy, dataclasses, re, abc).
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field


# ===========================================================================
# WORLD MODEL — plain data. The Memento is just a deep copy of this.
# ===========================================================================

@dataclass
class Enemy:
    name: str
    hp: int
    damage: int
    strategy: str = "aggressive"     # STRATEGY key (see COMBAT_STRATEGIES)


@dataclass
class Room:
    name: str
    description: str
    exits: dict = field(default_factory=dict)      # direction -> room name
    items: list = field(default_factory=list)
    enemy: Enemy | None = None


@dataclass
class World:
    """The entire mutable game state. Snapshot this to undo/redo."""
    rooms: dict
    player_room: str
    player_hp: int = 100
    inventory: list = field(default_factory=list)
    mode: str = "exploring"          # drives the STATE pattern
    won: bool = False

    @property
    def current_room(self) -> Room:
        return self.rooms[self.player_room]

    def has_weapon(self) -> bool:
        return "sword" in self.inventory


def build_world() -> World:
    rooms = {
        "entrance": Room("entrance", "A damp stone entrance.",
                         exits={"east": "hall"}),
        "hall": Room("hall", "A torch-lit hall.",
                     exits={"north": "armory", "east": "throne", "west": "entrance"}),
        "armory": Room("armory", "A dusty armory.",
                       exits={"south": "hall"}, items=["sword"]),
        "throne": Room("throne", "The throne room. A dragon coils around the throne.",
                       exits={"west": "hall"},
                       enemy=Enemy("dragon", hp=45, damage=10, strategy="aggressive")),
    }
    return World(rooms=rooms, player_room="entrance")


# ===========================================================================
# STRATEGY — pluggable enemy combat behavior
# ===========================================================================
# Each strategy maps (enemy, player_hp) -> damage dealt to the player.

def aggressive_strategy(enemy: Enemy, player_hp: int) -> int:
    return enemy.damage                      # always hits full


def cautious_strategy(enemy: Enemy, player_hp: int) -> int:
    return enemy.damage // 2 if player_hp > 30 else enemy.damage


COMBAT_STRATEGIES = {
    "aggressive": aggressive_strategy,
    "cautious": cautious_strategy,
}


# ===========================================================================
# OBSERVER — EventBus + subscribers that react to game events
# ===========================================================================

class Observer(ABC):
    @abstractmethod
    def on_event(self, event: str, payload: dict) -> None:
        ...


class EventBus:
    def __init__(self):
        self._subscribers: list[Observer] = []

    def subscribe(self, observer: Observer) -> None:
        self._subscribers.append(observer)

    def publish(self, event: str, **payload) -> None:
        for sub in self._subscribers:
            sub.on_event(event, payload)


class Chronicle(Observer):
    """Prints a running narration of notable events."""
    def __init__(self):
        self.lines: list[str] = []

    def on_event(self, event, payload):
        narration = {
            "moved": lambda p: f"    You enter the {p['room']}.",
            "item_taken": lambda p: f"    You pick up the {p['item']}.",
            "combat_started": lambda p: f"    A {p['enemy']} blocks your path!",
            "player_damaged": lambda p: f"    The {p['enemy']} hits you for {p['damage']} (hp={p['hp']}).",
            "enemy_hit": lambda p: f"    You strike the {p['enemy']} for {p['damage']} (enemy hp={p['hp']}).",
            "enemy_defeated": lambda p: f"    The {p['enemy']} falls!",
            "fled": lambda p: f"    You flee back to the {p['room']}.",
            "game_over": lambda p: "    You have died. GAME OVER.",
            "victory": lambda p: "    The dungeon is cleared. VICTORY!",
        }.get(event)
        if narration:
            line = narration(payload)
            self.lines.append(line)
            print(line)


class QuestLog(Observer):
    """Tracks progress toward the quest goal."""
    def __init__(self):
        self.enemies_defeated = 0
        self.reached_throne = False
        self.complete = False

    def on_event(self, event, payload):
        if event == "enemy_defeated":
            self.enemies_defeated += 1
        elif event == "moved" and payload.get("room") == "throne":
            self.reached_throne = True
        if self.enemies_defeated >= 1 and not self.complete:
            self.complete = True
            print("    [QUEST] 'Slay the dragon' complete!")


class AchievementSystem(Observer):
    """Unlocks one-shot achievements."""
    def __init__(self):
        self.unlocked: set[str] = set()

    def _unlock(self, name):
        if name not in self.unlocked:
            self.unlocked.add(name)
            print(f"    [ACHIEVEMENT] {name}")

    def on_event(self, event, payload):
        if event == "enemy_hit" and "First Blood" not in self.unlocked:
            self._unlock("First Blood")
        elif event == "victory":
            self._unlock("Dragonslayer")


# ===========================================================================
# COMMAND — world-mutating actions as objects
# ===========================================================================

class Command(ABC):
    @abstractmethod
    def execute(self, engine: "GameEngine") -> str:
        """Mutate the world; return a status message. Raise on illegal use."""
        ...


class MoveCommand(Command):
    def __init__(self, direction: str):
        self.direction = direction

    def execute(self, engine):
        world = engine.world
        room = world.current_room
        if self.direction not in room.exits:
            raise ActionError(f"You can't go {self.direction} from here.")
        dest = room.exits[self.direction]
        world.player_room = dest
        engine.bus.publish("moved", room=dest)
        # Entering a room with a live enemy starts combat (STATE transition).
        if world.current_room.enemy and world.current_room.enemy.hp > 0:
            world.mode = "combat"
            engine.bus.publish("combat_started", enemy=world.current_room.enemy.name)
        return f"Moved {self.direction} to {dest}."


class TakeCommand(Command):
    def __init__(self, item: str):
        self.item = item

    def execute(self, engine):
        world = engine.world
        room = world.current_room
        if self.item not in room.items:
            raise ActionError(f"There is no {self.item} here.")
        room.items.remove(self.item)
        world.inventory.append(self.item)
        engine.bus.publish("item_taken", item=self.item)
        return f"Took {self.item}."


class AttackCommand(Command):
    def execute(self, engine):
        world = engine.world
        enemy = world.current_room.enemy
        if enemy is None or enemy.hp <= 0:
            raise ActionError("There is nothing to attack.")
        player_damage = 15 if world.has_weapon() else 5
        enemy.hp = max(0, enemy.hp - player_damage)
        engine.bus.publish("enemy_hit", enemy=enemy.name, damage=player_damage, hp=enemy.hp)
        if enemy.hp == 0:
            engine.bus.publish("enemy_defeated", enemy=enemy.name)
            world.mode = "exploring"
            # Clearing the final enemy in the throne room wins the game.
            if world.player_room == "throne":
                world.won = True
                world.mode = "gameover"
                engine.bus.publish("victory")
            return f"You defeated the {enemy.name}!"
        # Enemy counterattacks via its STRATEGY.
        strategy = COMBAT_STRATEGIES[enemy.strategy]
        dmg = strategy(enemy, world.player_hp)
        world.player_hp = max(0, world.player_hp - dmg)
        engine.bus.publish("player_damaged", enemy=enemy.name, damage=dmg, hp=world.player_hp)
        if world.player_hp == 0:
            world.mode = "gameover"
            engine.bus.publish("game_over")
            return "You have been slain."
        return f"You hit the {enemy.name}."


class FleeCommand(Command):
    def execute(self, engine):
        world = engine.world
        room = world.current_room
        # Flee back the way that leads out (any exit); leave the enemy alive.
        exit_dir = next(iter(room.exits))
        dest = room.exits[exit_dir]
        world.player_room = dest
        world.mode = "exploring"
        engine.bus.publish("fled", room=dest)
        return f"Fled to {dest}."


class ActionError(Exception):
    """Raised when a command is illegal in the current context."""


# ===========================================================================
# INTERPRETER — raw text -> ParsedCommand (verb + args)
# ===========================================================================

@dataclass
class ParsedCommand:
    verb: str
    args: list


# Synonyms let the DSL feel natural; the grammar itself is (verb arg*).
_VERB_SYNONYMS = {
    "go": "move", "move": "move", "walk": "move",
    "take": "take", "grab": "take", "pick": "take",
    "attack": "attack", "hit": "attack", "fight": "attack",
    "flee": "flee", "run": "flee",
    "undo": "undo", "redo": "redo",
    "look": "look", "help": "help", "quit": "quit",
}
_DIRECTIONS = {"north", "south", "east", "west"}
_TOKEN_RE = re.compile(r"[a-z]+")


class CommandInterpreter:
    """Tokenizes and parses a line of player input into a ParsedCommand."""

    def parse(self, text: str) -> ParsedCommand:
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            raise ActionError("Say something.")
        raw_verb, *rest = tokens
        # "pick up sword" -> drop the filler word "up"
        rest = [t for t in rest if t != "up"]
        if raw_verb not in _VERB_SYNONYMS:
            raise ActionError(f"I don't understand '{raw_verb}'.")
        verb = _VERB_SYNONYMS[raw_verb]
        if verb == "move" and rest and rest[0] not in _DIRECTIONS:
            raise ActionError(f"'{rest[0]}' is not a direction.")
        return ParsedCommand(verb=verb, args=rest)


# ===========================================================================
# CHAIN OF RESPONSIBILITY — route a ParsedCommand to the right handler
# ===========================================================================

class Handler(ABC):
    def __init__(self):
        self._next: Handler | None = None

    def set_next(self, nxt: "Handler") -> "Handler":
        self._next = nxt
        return nxt

    def handle(self, parsed: ParsedCommand, engine: "GameEngine"):
        if self.can_handle(parsed):
            return self.process(parsed, engine)
        if self._next:
            return self._next.handle(parsed, engine)
        raise ActionError(f"No handler for '{parsed.verb}'.")

    @abstractmethod
    def can_handle(self, parsed: ParsedCommand) -> bool:
        ...

    @abstractmethod
    def process(self, parsed: ParsedCommand, engine: "GameEngine"):
        ...


class MetaHandler(Handler):
    """undo / redo / look / help — engine-level, not undoable domain actions."""
    _VERBS = {"undo", "redo", "look", "help", "quit"}

    def can_handle(self, parsed):
        return parsed.verb in self._VERBS

    def process(self, parsed, engine):
        if parsed.verb == "undo":
            return engine.undo()
        if parsed.verb == "redo":
            return engine.redo()
        if parsed.verb == "look":
            r = engine.world.current_room
            return f"{r.description} Exits: {', '.join(r.exits)}."
        if parsed.verb == "help":
            return "Verbs: go/take/attack/flee/undo/redo/look."
        return "Bye."


class MovementHandler(Handler):
    def can_handle(self, parsed):
        return parsed.verb == "move"

    def process(self, parsed, engine):
        if not parsed.args:
            raise ActionError("Go where?")
        return engine.run_command(MoveCommand(parsed.args[0]))


class ItemHandler(Handler):
    def can_handle(self, parsed):
        return parsed.verb == "take"

    def process(self, parsed, engine):
        if not parsed.args:
            raise ActionError("Take what?")
        return engine.run_command(TakeCommand(parsed.args[0]))


class CombatHandler(Handler):
    def can_handle(self, parsed):
        return parsed.verb in ("attack", "flee")

    def process(self, parsed, engine):
        cmd = AttackCommand() if parsed.verb == "attack" else FleeCommand()
        return engine.run_command(cmd)


# ===========================================================================
# STATE — legal actions depend on the current mode
# ===========================================================================

class GameStateBase(ABC):
    """Each State whitelists the verbs it permits before delegating."""
    name = "base"
    allowed: set = set()

    def validate(self, parsed: ParsedCommand) -> None:
        # Meta verbs are always allowed regardless of mode.
        if parsed.verb in {"undo", "redo", "look", "help", "quit"}:
            return
        if parsed.verb not in self.allowed:
            raise ActionError(
                f"You can't '{parsed.verb}' while {self.name}.")


class ExploringState(GameStateBase):
    name = "exploring"
    allowed = {"move", "take"}


class CombatState(GameStateBase):
    name = "in combat"
    allowed = {"attack", "flee"}


class GameOverState(GameStateBase):
    name = "game over"
    allowed = set()   # nothing but undo/meta


STATES = {
    "exploring": ExploringState(),
    "combat": CombatState(),
    "gameover": GameOverState(),
}


# ===========================================================================
# GAME ENGINE — wires every pattern together
# ===========================================================================

class GameEngine:
    def __init__(self, world: World):
        self.world = world
        self.bus = EventBus()
        self.interpreter = CommandInterpreter()
        # Build the Chain of Responsibility once.
        meta = MetaHandler()
        meta.set_next(MovementHandler()).set_next(ItemHandler()).set_next(CombatHandler())
        self._chain = meta
        # Memento stacks for undo/redo.
        self._undo_stack: list[World] = []
        self._redo_stack: list[World] = []

    # -- Observer wiring --
    def add_observer(self, observer: Observer) -> None:
        self.bus.subscribe(observer)

    @property
    def state(self) -> GameStateBase:
        """STATE is derived from the world's mode, so undo restores it too."""
        return STATES[self.world.mode]

    # -- Memento --
    def _snapshot(self) -> World:
        return deepcopy(self.world)

    def run_command(self, command: Command) -> str:
        """Snapshot (MEMENTO) then execute a domain COMMAND."""
        self._undo_stack.append(self._snapshot())
        self._redo_stack.clear()
        try:
            return command.execute(self)
        except ActionError:
            self._undo_stack.pop()   # illegal action: discard the snapshot
            raise

    def undo(self) -> str:
        if not self._undo_stack:
            return "Nothing to undo."
        self._redo_stack.append(self._snapshot())
        self.world = self._undo_stack.pop()
        return "Undone."

    def redo(self) -> str:
        if not self._redo_stack:
            return "Nothing to redo."
        self._undo_stack.append(self._snapshot())
        self.world = self._redo_stack.pop()
        return "Redone."

    # -- The full input pipeline: INTERPRETER -> STATE -> CHAIN -> COMMAND --
    def handle(self, text: str) -> str:
        parsed = self.interpreter.parse(text)      # INTERPRETER
        self.state.validate(parsed)                # STATE gate
        return self._chain.handle(parsed, self)    # CHAIN OF RESPONSIBILITY


# ===========================================================================
# DRIVER — a scripted play-through with assertions
# ===========================================================================

def main():
    print("=" * 64)
    print("  PHASE 4 CAPSTONE: TEXT-ADVENTURE GAME ENGINE")
    print("=" * 64)

    engine = GameEngine(build_world())
    chronicle = Chronicle()
    quests = QuestLog()
    achievements = AchievementSystem()
    for obs in (chronicle, quests, achievements):
        engine.add_observer(obs)

    def do(cmd):
        print(f"\n> {cmd}")
        try:
            print(f"  {engine.handle(cmd)}")
        except ActionError as e:
            print(f"  [blocked] {e}")

    # --- Act 1: explore & gear up ---
    print("\n--- ACT 1: Explore the dungeon ---")
    do("look")
    do("go east")                       # -> hall
    do("go north")                      # -> armory
    do("take sword")
    assert "sword" in engine.world.inventory

    # --- Undo / redo genuinely work across the MEMENTO stack ---
    print("\n--- Undo / redo the pickup ---")
    do("undo")                          # sword back on the floor
    assert "sword" not in engine.world.inventory
    assert "sword" in engine.world.current_room.items
    do("redo")                          # sword back in the pack
    assert "sword" in engine.world.inventory
    assert "sword" not in engine.world.current_room.items

    # --- Undo across a move as well (multi-step) ---
    do("go south")                      # -> hall
    assert engine.world.player_room == "hall"
    do("undo")                          # back to armory
    assert engine.world.player_room == "armory"
    do("go south")                      # -> hall again (clears redo)
    assert engine.world.player_room == "hall"

    # --- Act 2: STATE transition into combat, guarded by the STATE gate ---
    print("\n--- ACT 2: Enter the throne room (combat) ---")
    do("go east")                       # -> throne, enemy present -> combat
    assert engine.world.mode == "combat"
    do("go west")                       # illegal while in combat (STATE blocks)
    assert engine.world.mode == "combat"

    # --- Act 3: fight the dragon to the death (deterministic) ---
    print("\n--- ACT 3: Slay the dragon ---")
    while engine.world.mode == "combat":
        do("attack")
    assert engine.world.won is True
    assert engine.world.mode == "gameover"
    assert quests.enemies_defeated == 1
    assert "Dragonslayer" in achievements.unlocked
    assert "First Blood" in achievements.unlocked
    assert engine.world.player_hp > 0    # survived with hp to spare

    # --- Rewind the whole victory with undo, then replay with redo ---
    print("\n--- Undo the killing blow, then redo it ---")
    do("undo")
    assert engine.world.won is False
    assert engine.world.mode == "combat"     # STATE restored from memento
    do("redo")
    assert engine.world.won is True

    print("\n" + "=" * 64)
    print("  SESSION SUMMARY")
    print("=" * 64)
    print(f"  Final HP:            {engine.world.player_hp}")
    print(f"  Inventory:           {engine.world.inventory}")
    print(f"  Enemies defeated:    {quests.enemies_defeated}")
    print(f"  Quest complete:      {quests.complete}")
    print(f"  Achievements:        {sorted(achievements.unlocked)}")
    print(f"  Chronicle entries:   {len(chronicle.lines)}")
    print("\n  All assertions passed — undo/redo, state, observers verified.")


if __name__ == "__main__":
    main()
