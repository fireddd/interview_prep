"""
=============================================================================
MODULE 3.1: Adapter Pattern
=============================================================================

INTENT: Convert the interface of a class into another interface that clients
        expect. Adapter lets incompatible interfaces work together.

ANALOGY: A power adapter lets a US plug work in a European outlet.
         The plug doesn't change, the outlet doesn't change — the adapter
         translates between them.

WHEN TO USE:
  - Integrating third-party libraries with different interfaces
  - Working with legacy code that can't be modified
  - Making incompatible classes work together

=============================================================================
1. THE PROBLEM — Incompatible Interfaces
=============================================================================
"""

from typing import Protocol


class MediaPlayer(Protocol):
    """Interface your application expects."""
    def play(self, filename: str) -> str: ...
    def stop(self) -> str: ...


class OldMusicLibrary:
    """Third-party library with a DIFFERENT interface. Can't modify it."""
    def start_playback(self, track_path: str) -> str:
        return f"[OldLib] Playing: {track_path}"

    def halt_playback(self) -> str:
        return "[OldLib] Stopped"


class NewStreamingAPI:
    """Another third-party with YET ANOTHER interface."""
    def stream(self, url: str, quality: str = "high") -> str:
        return f"[Stream] Streaming {url} ({quality})"

    def disconnect(self) -> str:
        return "[Stream] Disconnected"


"""
=============================================================================
2. OBJECT ADAPTER (Composition) — Preferred
=============================================================================

Wraps the adaptee, delegates calls. Works with any adaptee instance.
"""


class OldLibraryAdapter:
    """Adapts OldMusicLibrary to MediaPlayer interface."""
    def __init__(self, old_library: OldMusicLibrary):
        self._lib = old_library

    def play(self, filename: str) -> str:
        return self._lib.start_playback(filename)

    def stop(self) -> str:
        return self._lib.halt_playback()


class StreamingAdapter:
    """Adapts NewStreamingAPI to MediaPlayer interface."""
    def __init__(self, api: NewStreamingAPI, quality: str = "high"):
        self._api = api
        self._quality = quality

    def play(self, filename: str) -> str:
        return self._api.stream(filename, self._quality)

    def stop(self) -> str:
        return self._api.disconnect()


def play_music(player: MediaPlayer, track: str):
    """Client code — works with ANY MediaPlayer, doesn't know about adapters."""
    print(player.play(track))
    print(player.stop())


"""
=============================================================================
3. CLASS ADAPTER (Inheritance) — Less Common in Python
=============================================================================

Inherits from BOTH the target interface and the adaptee.
Works but creates tighter coupling.
"""


class OldLibClassAdapter(OldMusicLibrary):
    """Inherits OldMusicLibrary, adapts to MediaPlayer interface."""
    def play(self, filename: str) -> str:
        return self.start_playback(filename)

    def stop(self) -> str:
        return self.halt_playback()


"""
Object Adapter (composition) is generally PREFERRED because:
  ✅ Works with any instance of the adaptee
  ✅ Can adapt multiple adaptees
  ✅ Looser coupling
  ❌ Class Adapter: tied to a specific class hierarchy


=============================================================================
4. PYTHON-SPECIFIC: Callable Adapter
=============================================================================

Adapt functions to expected interfaces using simple wrappers:
"""


def celsius_to_fahrenheit(celsius):
    return celsius * 9/5 + 32


class TemperatureSensor:
    """Returns temperature in Celsius."""
    def read(self):
        return 22.5


class FahrenheitAdapter:
    """Adapts any sensor to return Fahrenheit."""
    def __init__(self, sensor, converter=celsius_to_fahrenheit):
        self._sensor = sensor
        self._convert = converter

    def read(self):
        return self._convert(self._sensor.read())


"""
=============================================================================
5. DATA ADAPTER — Transforming Data Formats
=============================================================================

Very common in real-world Python: adapting between data formats.
"""


class XMLData:
    def get_data(self):
        return "<user><name>Alice</name><age>30</age></user>"


class JSONAdapter:
    """Adapts XML data source to return JSON-like dicts."""
    def __init__(self, xml_source: XMLData):
        self._source = xml_source

    def get_data(self) -> dict:
        raw = self._source.get_data()
        name = raw.split("<name>")[1].split("</name>")[0]
        age = int(raw.split("<age>")[1].split("</age>")[0])
        return {"name": name, "age": age}


"""
=============================================================================
THE GOTCHA — "In Python duck typing makes Adapter pointless"
=============================================================================

THE MISCONCEPTION:
  "Python has duck typing. If two objects both have the method I need, I just
   call it. And if the names differ, I write a two-line wrapper. So Adapter is
   never a real 'pattern' — it's always trivial boilerplate."

There is a grain of truth here, and it's a trap. A wrapper that ONLY renames a
method IS boilerplate — and a code reviewer is right to ask "why not just call
it directly?" So when does a wrapper stop being pointless and start earning the
name "Adapter"? Draw the boundary at THREE things — a wrapper needs at least one
of them to justify itself:

  1. It translates SEMANTICS, not just spelling.
     Renaming `start_playback` → `play` is spelling. But `stream(url, quality)`
     → `play(filename)` had to DECIDE what "quality" means when the caller only
     gave a filename (StreamingAdapter froze it to "high" in __init__). And
     JSONAdapter parses XML into a dict — that is a real transformation, not a
     rename. Semantic translation is work the caller would otherwise have to do
     at every call site.

  2. It gives you a STABLE SEAM.
     The whole app codes against `MediaPlayer`. The messy, mismatched vendor
     surface (`start_playback`, `stream`, `disconnect`…) is quarantined inside
     ONE class. When the vendor renames a method or you swap vendors entirely,
     exactly one file changes — the adapter — and no call site moves. Inline
     `obj.stream(...)` calls scattered across the codebase give you no such seam.

  3. It ISOLATES a dependency you don't OWN.
     This is the sharpest part of the boundary: the adaptee is third-party /
     legacy code you cannot edit. You can't add a `play` method to
     `OldMusicLibrary` — you don't control it. The adapter is the ONE place your
     code is allowed to touch that foreign surface. That containment is the
     value, and duck typing does nothing for it.

THE RULE OF THUMB:
  Wrapper that only renames a method on code YOU own → delete it, call directly.
  Wrapper that translates meaning / pins a seam / fences off a dependency you
  DON'T own → that's a genuine Adapter, and it earns its keep. The pattern isn't
  the wrapper; it's the BOUNDARY the wrapper defends.


=============================================================================
6. ADAPTER vs DECORATOR vs PROXY vs FACADE
=============================================================================

| Pattern   | Intent                                        |
|-----------|-----------------------------------------------|
| Adapter   | Make incompatible interface compatible         |
| Decorator | Add behavior while keeping the same interface  |
| Proxy     | Control access with the same interface          |
| Facade    | Simplify a complex subsystem                   |

KEY: Adapter CHANGES the interface. Decorator/Proxy KEEP the same interface.


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Adapter translates one interface to another
2. Object Adapter (composition) > Class Adapter (inheritance)
3. In Python, duck typing means "adapter" is often just a thin wrapper
4. Common real-world use: integrating third-party APIs, data format conversion
5. Adapter changes the interface; Decorator enhances it
"""

if __name__ == "__main__":
    print("=== Object Adapter ===")
    play_music(OldLibraryAdapter(OldMusicLibrary()), "song.mp3")
    print()
    play_music(StreamingAdapter(NewStreamingAPI()), "https://stream/song")

    print("\n=== Data Adapter ===")
    xml = XMLData()
    adapter = JSONAdapter(xml)
    print(f"  XML → JSON: {adapter.get_data()}")

    print("\n=== Callable Adapter ===")
    sensor = TemperatureSensor()
    f_sensor = FahrenheitAdapter(sensor)
    print(f"  Celsius: {sensor.read()}°C")
    print(f"  Fahrenheit: {f_sensor.read():.1f}°F")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Adapter: making incompatible interfaces work
#   together (object vs class adapter)
#   https://refactoring.guru/design-patterns/adapter
# - SourceMaking -- Adapter: the wrapper/translator structure
#   https://sourcemaking.com/design_patterns/adapter
# - GoF, "Design Patterns" -- Adapter (Structural)
# =============================================================================
