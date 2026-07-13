"""
=============================================================================
MODULE 2.3: Builder Pattern
=============================================================================

INTENT: Separate the construction of a complex object from its
        representation, so the same construction process can create
        different representations.

WHEN TO USE:
  - Object has many optional parameters (constructor with 10+ args)
  - Object needs step-by-step construction
  - You want to create different representations of the same object

=============================================================================
1. THE PROBLEM — Telescoping Constructors
=============================================================================
"""


# ❌ Too many parameters, easy to mix up order
class ServerConfigBad:
    def __init__(self, host, port, max_conn, timeout, ssl, log_level,
                 retry, cache_size, workers, debug):
        pass


# server = ServerConfigBad("localhost", 8080, 100, 30, True, "INFO",
#                          3, 512, 4, False)
# Which arg is timeout? cache_size? Easy to get wrong.


"""
=============================================================================
2. CLASSIC BUILDER (GoF Style)
=============================================================================

Components:
  Product    → the complex object being built
  Builder    → abstract interface for construction steps
  ConcreteBuilder → implements the steps
  Director   → orchestrates the build sequence
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class Computer:
    cpu: str = ""
    ram: int = 0
    storage: str = ""
    gpu: str = ""
    os: str = ""


class ComputerBuilder(ABC):
    @abstractmethod
    def set_cpu(self) -> "ComputerBuilder": pass
    @abstractmethod
    def set_ram(self) -> "ComputerBuilder": pass
    @abstractmethod
    def set_storage(self) -> "ComputerBuilder": pass
    @abstractmethod
    def set_gpu(self) -> "ComputerBuilder": pass
    @abstractmethod
    def set_os(self) -> "ComputerBuilder": pass
    @abstractmethod
    def build(self) -> Computer: pass


class GamingComputerBuilder(ComputerBuilder):
    def __init__(self):
        self._computer = Computer()

    def set_cpu(self):
        self._computer.cpu = "Intel i9-13900K"
        return self

    def set_ram(self):
        self._computer.ram = 64
        return self

    def set_storage(self):
        self._computer.storage = "2TB NVMe SSD"
        return self

    def set_gpu(self):
        self._computer.gpu = "RTX 4090"
        return self

    def set_os(self):
        self._computer.os = "Windows 11"
        return self

    def build(self):
        return self._computer


class OfficeComputerBuilder(ComputerBuilder):
    def __init__(self):
        self._computer = Computer()

    def set_cpu(self):
        self._computer.cpu = "Intel i5-13400"
        return self

    def set_ram(self):
        self._computer.ram = 16
        return self

    def set_storage(self):
        self._computer.storage = "512GB SSD"
        return self

    def set_gpu(self):
        self._computer.gpu = "Integrated"
        return self

    def set_os(self):
        self._computer.os = "Ubuntu 22.04"
        return self

    def build(self):
        return self._computer


class Director:
    """Orchestrates the build steps in a specific order."""
    def construct(self, builder: ComputerBuilder) -> Computer:
        return (builder
                .set_cpu()
                .set_ram()
                .set_storage()
                .set_gpu()
                .set_os()
                .build())


"""
=============================================================================
3. PYTHONIC BUILDER — Fluent Interface
=============================================================================

The most common Python approach: method chaining that returns self.
"""


class ServerConfig:
    def __init__(self):
        self._host = "localhost"
        self._port = 8080
        self._max_connections = 100
        self._timeout = 30
        self._ssl = False
        self._log_level = "INFO"
        self._workers = 1

    def host(self, host: str) -> "ServerConfig":
        self._host = host
        return self

    def port(self, port: int) -> "ServerConfig":
        self._port = port
        return self

    def max_connections(self, n: int) -> "ServerConfig":
        self._max_connections = n
        return self

    def timeout(self, seconds: int) -> "ServerConfig":
        self._timeout = seconds
        return self

    def ssl(self, enabled: bool = True) -> "ServerConfig":
        self._ssl = enabled
        return self

    def log_level(self, level: str) -> "ServerConfig":
        self._log_level = level
        return self

    def workers(self, n: int) -> "ServerConfig":
        self._workers = n
        return self

    def build(self) -> dict:
        return {
            "host": self._host,
            "port": self._port,
            "max_connections": self._max_connections,
            "timeout": self._timeout,
            "ssl": self._ssl,
            "log_level": self._log_level,
            "workers": self._workers,
        }


# Usage — reads like English:
# config = (ServerConfig()
#     .host("api.example.com")
#     .port(443)
#     .ssl()
#     .workers(4)
#     .timeout(60)
#     .build())


"""
=============================================================================
4. DATACLASS WITH OPTIONAL FIELDS — Simplest Python "Builder"
=============================================================================

For many cases, a dataclass with defaults IS the builder:
"""


@dataclass
class EmailMessage:
    to: str
    subject: str
    body: str = ""
    cc: list[str] = field(default_factory=list)
    bcc: list[str] = field(default_factory=list)
    attachments: list[str] = field(default_factory=list)
    priority: str = "normal"
    html: bool = False


# Named arguments = self-documenting construction:
# msg = EmailMessage(
#     to="alice@example.com",
#     subject="Hello",
#     body="Hi Alice!",
#     cc=["bob@example.com"],
#     priority="high",
# )


"""
-----------------------------------------------------------------------------
FASTEST WAY: Don't write a builder — use dataclass or a generic fluent builder
-----------------------------------------------------------------------------

1) PREFERRED: @dataclass with defaults + keyword args (zero builder code)
   Define once; construct with only the args you need. No custom Builder class.

2) If you want fluent chaining without one set_ method per field: use SimpleBuilder.
"""


class SimpleBuilder:
    """Minimal fluent builder — one class for any config. No per-field methods."""
    def __init__(self, **defaults):
        self._data = dict(defaults)

    def set(self, key: str, value) -> "SimpleBuilder":
        self._data[key] = value
        return self

    def build(self) -> dict:
        return dict(self._data)


# config = SimpleBuilder(host="localhost", port=8080).set("host", "api.example.com").set("port", 443).build()


"""
=============================================================================
5. STEP BUILDER — Enforcing Build Order
=============================================================================

When steps MUST happen in a specific order:

THE TYPESTATE IDEA — encoding "what's allowed next" in the TYPE

A normal fluent builder lets you call methods in any order (and forget some). A
step builder makes ILLEGAL ORDERINGS UNTYPEABLE. The trick: each step's RETURN
TYPE is a different protocol that only exposes the NEXT legal method. The type,
not a runtime check, walks you through the sequence.

Read the return annotations as a state machine — the "state" is which protocol
you currently hold:

    NeedsCpu ──.cpu()──▶ NeedsRam ──.ram()──▶ NeedsStorage ──.storage()──▶ CanBuild ──.build()──▶ dict

  - You start holding a `NeedsCpu`. Its ONLY method is `cpu()`, so the only move
    a type checker permits is calling `cpu()`.
  - `cpu()` is annotated `-> NeedsRam`. Now you hold a `NeedsRam`, whose only
    method is `ram()`. You literally cannot call `storage()` or `build()` yet —
    those names don't exist on `NeedsRam`, so mypy/pyright flags it as an error.
  - …and so on until `CanBuild`, the only state that exposes `build()`.

So "you must call cpu before ram before storage before build" is not written as
validation logic — it's woven into the chain of return types. Skipping or
reordering a step is a TYPE ERROR, caught by the checker before the code runs.
This is the "typestate" pattern: the object's type changes as it progresses
through its lifecycle, and each type permits only the operations legal in that
state.
"""

from typing import Protocol


class NeedsCpu(Protocol):
    def cpu(self, cpu: str) -> "NeedsRam": ...


class NeedsRam(Protocol):
    def ram(self, gb: int) -> "NeedsStorage": ...


class NeedsStorage(Protocol):
    def storage(self, desc: str) -> "CanBuild": ...


class CanBuild(Protocol):
    def build(self) -> dict: ...


class StepBuilder:
    """Forces: cpu → ram → storage → build."""
    def __init__(self):
        self._config = {}

    def cpu(self, cpu: str):
        self._config["cpu"] = cpu
        return self

    def ram(self, gb: int):
        self._config["ram"] = gb
        return self

    def storage(self, desc: str):
        self._config["storage"] = desc
        return self

    def build(self) -> dict:
        required = ["cpu", "ram", "storage"]
        for key in required:
            if key not in self._config:
                raise ValueError(f"Missing required: {key}")
        return dict(self._config)


"""
THE SUBTLETY — the ordering guarantee is COMPILE-TIME ONLY (look closely)

Here's the part that trips people up if they think the object enforces the order.
It doesn't. Look at the concrete `StepBuilder`: every method just mutates
`self._config` and `return self` — the SAME object each time. The four protocols
(`NeedsCpu` … `CanBuild`) are only ANNOTATIONS the type checker reads; at runtime
`StepBuilder` has all four methods available on one instance, all the time.

Consequences to be honest about:
  - The clean forced chain — `StepBuilder().cpu("M2").ram(16).storage("512GB")
    .build()` — is guaranteed IN ORDER only because a type checker verified it
    against the protocol return types. That guarantee is supplied by the
    ANNOTATIONS, not by the runtime object.
  - At runtime, nothing stops `StepBuilder().build()` or `.storage(...).cpu(...)`.
    Python won't complain about the order — every method exists on the instance.
    The ONLY runtime safety net is the explicit completeness check inside
    `build()` (the `required = [...]` loop), which raises if a field is missing.
    That catches "you skipped a step," but it does NOT catch "you called them out
    of order," and it only fires at `build()` time, not at the offending call.

So the two mechanisms are doing different jobs: the Protocol return types give a
COMPILE-TIME ordering guarantee (and only if you actually run a type checker),
while the runtime object gives only a COMPLETENESS check at `build()`. A truly
runtime-enforced step builder would return DIFFERENT small objects per step
(each exposing only the next method) instead of `self` — more classes, more
allocation, which is why the annotate-`self` shortcut is the common Python
compromise.
"""


"""
=============================================================================
6. BUILDER vs CONSTRUCTOR vs FACTORY
=============================================================================

| Approach      | Use when                                    |
|---------------|---------------------------------------------|
| Constructor   | Few parameters, all required                |
| Factory       | Choose between types, simple creation        |
| Builder       | Many optional params, step-by-step creation  |
| Dataclass     | Data container with defaults                 |

PYTHON TIPS:
  - keyword arguments often eliminate the need for Builder
  - @dataclass with defaults covers 80% of "Builder" use cases
  - Use fluent Builder when construction has ordering/validation logic


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Builder separates complex construction from the final object
2. Classic GoF: Builder + Director + Product
3. Pythonic: fluent interface (method chaining returning self)
4. Simplest: @dataclass with default values + keyword args
5. Use Builder when construction involves validation, ordering, or complexity
"""

if __name__ == "__main__":
    print("=== Classic Builder ===")
    director = Director()
    gaming = director.construct(GamingComputerBuilder())
    office = director.construct(OfficeComputerBuilder())
    print(f"  Gaming: {gaming}")
    print(f"  Office: {office}")

    print("\n=== Fluent Builder ===")
    config = (ServerConfig()
              .host("api.example.com")
              .port(443)
              .ssl()
              .workers(4)
              .timeout(60)
              .build())
    print(f"  Config: {config}")

    print("\n=== Dataclass 'Builder' ===")
    msg = EmailMessage(
        to="alice@example.com",
        subject="Hello",
        body="Hi Alice!",
        cc=["bob@example.com"],
        priority="high",
    )
    print(f"  Email: {msg}")

    print("\n=== Step Builder ===")
    pc = StepBuilder().cpu("M2").ram(16).storage("512GB").build()
    print(f"  PC: {pc}")

    print("\n=== SimpleBuilder (minimal code, no custom builder class) ===")
    config = SimpleBuilder(host="localhost", port=8080).set("host", "api.example.com").set("port", 443).build()
    print(f"  Config: {config}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Builder: step-by-step construction of complex
#   objects, director vs builder roles
#   https://refactoring.guru/design-patterns/builder
# - SourceMaking -- Builder: separating construction from representation
#   https://sourcemaking.com/design_patterns/builder
# - GoF, "Design Patterns" -- Builder (Creational)
# =============================================================================
