"""
=============================================================================
MODULE 4.4: Template Method Pattern
=============================================================================

INTENT: Define the skeleton of an algorithm in a base class, letting
        subclasses override specific steps without changing the algorithm's
        structure.

ANALOGY: A recipe template — "1. Prepare ingredients, 2. Cook, 3. Serve"
         The steps are fixed, but HOW you prepare/cook/serve varies.

=============================================================================
1. CLASSIC TEMPLATE METHOD (GoF)
=============================================================================

WHY DO WE NEED THIS?
CSVProcessor and JSONProcessor below differ in how they extract and how they
transform. They do NOT differ in the order those things happen: extract, then
transform, then load, then notify. Write each processor standalone and that
order gets copy-pasted into every one of them. Now the sequence is an
invariant that lives nowhere — it is merely a coincidence repeated N times.
Insert a validation step between extract and transform and you must remember
to edit all N; the one you forget still runs, silently skipping validation.

Template Method makes the sequence the thing you cannot override. process()
below is concrete, not abstract: it owns the order, and it is the only place
the order is written. The steps that genuinely vary are the abstract ones.
Control inverts — the subclass no longer calls the framework, the framework
calls the subclass (the Hollywood principle: don't call us, we'll call you).

Read the four step declarations closely, because the distinction is the lesson
and it is easy to skim past:
  - extract / transform are @abstractmethod → subclass MUST supply them.
    Forget one and Python refuses to instantiate the class.
  - load has a real default → subclass MAY override.
  - notify does nothing at all → a HOOK. It exists purely so a subclass can
    optionally hang behaviour off that point in the algorithm.
Choosing which of the three a step should be *is* the design work here.

The catch: this is inheritance, so the guarantee is softer than it looks.
Nothing stops a subclass from overriding process() itself and throwing the
invariant away. When the varying part is a whole algorithm rather than a step,
and especially when you want to swap it at runtime, use Strategy —
composition holds the line where inheritance only asks politely.
"""

from abc import ABC, abstractmethod


class DataProcessor(ABC):
    """Template Method: process() defines the algorithm skeleton."""

    def process(self, source: str) -> str:
        """THE template method — skeleton is FIXED."""
        data = self.extract(source)
        cleaned = self.transform(data)
        result = self.load(cleaned)
        self.notify(result)
        return result

    @abstractmethod
    def extract(self, source: str) -> list:
        """Step 1: Extract data (subclasses MUST implement)."""
        pass

    @abstractmethod
    def transform(self, data: list) -> list:
        """Step 2: Transform data (subclasses MUST implement)."""
        pass

    def load(self, data: list) -> str:
        """Step 3: Load data (optional override — has default)."""
        return f"Loaded {len(data)} records"

    def notify(self, result: str):
        """Hook: optional step (subclasses MAY override)."""
        pass   # default: do nothing


class CSVProcessor(DataProcessor):
    def extract(self, source):
        print(f"  Extracting CSV from {source}")
        return [{"name": "Alice", "age": 30}, {"name": "Bob", "age": 25}]

    def transform(self, data):
        print(f"  Transforming {len(data)} CSV records")
        return [d for d in data if d["age"] >= 25]

    def notify(self, result):
        print(f"  📧 CSV processing complete: {result}")


class JSONProcessor(DataProcessor):
    def extract(self, source):
        print(f"  Extracting JSON from {source}")
        return [{"id": 1, "value": 100}, {"id": 2, "value": 200}]

    def transform(self, data):
        print(f"  Transforming {len(data)} JSON records")
        return [{"id": d["id"], "value": d["value"] * 2} for d in data]


class APIProcessor(DataProcessor):
    def extract(self, source):
        print(f"  Fetching from API: {source}")
        return [{"endpoint": source, "status": "ok"}]

    def transform(self, data):
        return data

    def load(self, data):
        print(f"  Loading API data to cache")
        return f"Cached {len(data)} API responses"


"""
=============================================================================
2. KEY CONCEPTS
=============================================================================

ABSTRACT METHODS: Steps that MUST be overridden (no default).
  @abstractmethod def extract(self): ...

CONCRETE METHODS: Steps with defaults that MAY be overridden.
  def load(self, data): return f"Loaded {len(data)}"

HOOKS: Optional methods that do nothing by default.
  def notify(self, result): pass

THE HOLLYWOOD PRINCIPLE: "Don't call us, we'll call you."
  Base class calls the steps. Subclasses just provide implementations.


=============================================================================
3. PYTHONIC TEMPLATE METHOD — Higher-Order Functions
=============================================================================

When the algorithm is simple, pass steps as functions:
"""


def process_data(source, extract_fn, transform_fn, load_fn=None):
    """Template method as a function with injectable steps."""
    data = extract_fn(source)
    cleaned = transform_fn(data)
    if load_fn:
        return load_fn(cleaned)
    return f"Processed {len(cleaned)} records"


"""
=============================================================================
4. PYTHONIC TEMPLATE METHOD — Context Manager
=============================================================================

Context managers ARE a template method: setup → work → cleanup
"""

from contextlib import contextmanager


@contextmanager
def database_transaction(db_url):
    """Template: connect → yield (work) → commit/rollback"""
    print(f"  Connecting to {db_url}")
    try:
        yield db_url
        print("  COMMIT")
    except Exception as e:
        print(f"  ROLLBACK: {e}")
        raise
    finally:
        print("  Disconnecting")


"""
=============================================================================
5. REAL-WORLD: Game Loop Template
=============================================================================
"""


class Game(ABC):
    """Template Method for game loop."""

    def play(self, rounds: int = 3):
        """THE template method — game loop structure is FIXED."""
        self.initialize()
        for i in range(1, rounds + 1):
            print(f"\n  --- Round {i} ---")
            self.take_turn(i)
        winner = self.determine_winner()
        print(f"\n  🏆 Winner: {winner}")

    @abstractmethod
    def initialize(self): pass

    @abstractmethod
    def take_turn(self, round_num: int): pass

    @abstractmethod
    def determine_winner(self) -> str: pass


class DiceGame(Game):
    def __init__(self, players):
        self._players = players
        self._scores = {p: 0 for p in players}

    def initialize(self):
        print(f"  Starting dice game with {self._players}")

    def take_turn(self, round_num):
        import random
        for player in self._players:
            roll = random.randint(1, 6)
            self._scores[player] += roll
            print(f"  {player} rolled {roll} (total: {self._scores[player]})")

    def determine_winner(self):
        return max(self._scores, key=self._scores.get)


"""
=============================================================================
6. TEMPLATE METHOD vs STRATEGY
=============================================================================

| Aspect          | Template Method            | Strategy              |
|-----------------|---------------------------|-----------------------|
| Varies          | Steps within an algorithm | Entire algorithm      |
| Mechanism       | Inheritance (override)    | Composition (inject)  |
| Granularity     | Fine (individual steps)   | Coarse (whole algo)   |
| Coupling        | Tighter (base class)      | Looser (interface)    |

Template Method: "Override steps 2 and 4 of my algorithm"
Strategy: "Here's a completely different algorithm"

PYTHON TIP: Prefer Strategy (passing functions) for simple cases.
            Use Template Method when the algorithm skeleton is complex
            with many interdependent steps.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Template Method = fixed skeleton + variable steps
2. Three types of steps: abstract (required), concrete (default), hook (optional)
3. Follows Hollywood Principle: base class calls subclass, not vice versa
4. Pythonic alternatives: higher-order functions, context managers
5. Use for: ETL pipelines, game loops, document processing, test frameworks
6. Prefer Strategy when only one step varies
"""

if __name__ == "__main__":
    print("=== Classic Template Method ===")
    for proc in [CSVProcessor(), JSONProcessor(), APIProcessor()]:
        result = proc.process("data_source")
        print(f"  Result: {result}\n")

    print("=== Functional Template ===")
    result = process_data(
        "api.example.com",
        extract_fn=lambda s: [1, 2, 3, 4, 5],
        transform_fn=lambda d: [x for x in d if x > 2],
    )
    print(f"  {result}")

    print("\n=== Context Manager Template ===")
    with database_transaction("postgres://localhost") as db:
        print(f"  Working with {db}")

    print("\n=== Game Loop Template ===")
    game = DiceGame(["Alice", "Bob"])
    game.play(rounds=2)


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Template Method: fixed algorithm skeleton with
#   overridable steps and hooks
#   https://refactoring.guru/design-patterns/template-method
# - SourceMaking -- Template Method: the Hollywood Principle in action
#   https://sourcemaking.com/design_patterns/template_method
# - GoF, "Design Patterns" -- Template Method chapter (no stable URL)
# =============================================================================
