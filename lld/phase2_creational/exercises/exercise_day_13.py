"""
Module 2.2: Abstract Factory Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: How does Abstract Factory differ from Factory Method?
# A) They are the same
# B) Abstract Factory creates families of related objects, Factory Method creates one
# C) Abstract Factory is simpler
# D) Factory Method creates families

# Q2: In Python, what often replaces a full Abstract Factory hierarchy?
# A) A metaclass
# B) A dict mapping or module-level factory functions
# C) A global variable
# D) Only ABCs

# Q3: When should you use Abstract Factory?
# A) When you have a single product type
# B) When you need to create families of related objects that must be consistent
# C) When you only need a singleton
# D) Always

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Abstract Factory creates families of related objects
# Q2: B — Dicts and functions often replace full class hierarchies in Python
# Q3: B — When families of related objects must be consistent


# ============================================================================
# EXERCISE 1: UI Theme Factory
# ============================================================================
# Task: Create a UI widget factory that produces themed widgets:
#   - DarkThemeFactory produces DarkButton, DarkTextBox, DarkCheckbox
#   - LightThemeFactory produces LightButton, LightTextBox, LightCheckbox
#   - All buttons implement render(), all textboxes implement render(), etc.
#   - Create a build_ui(factory) function that creates a full UI

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod


class Button(ABC):
    @abstractmethod
    def render(self):
        pass


class TextBox(ABC):
    @abstractmethod
    def render(self):
        pass


class Checkbox(ABC):
    @abstractmethod
    def render(self):
        pass


class DarkButton(Button):
    def render(self):
        return "[Dark Button: white text on #333]"


class DarkTextBox(TextBox):
    def render(self):
        return "[Dark TextBox: #222 bg, white text]"


class DarkCheckbox(Checkbox):
    def render(self):
        return "[Dark Checkbox: cyan accent]"


class LightButton(Button):
    def render(self):
        return "[Light Button: black text on #fff]"


class LightTextBox(TextBox):
    def render(self):
        return "[Light TextBox: #fafafa bg, black text]"


class LightCheckbox(Checkbox):
    def render(self):
        return "[Light Checkbox: blue accent]"


class UIFactory(ABC):
    @abstractmethod
    def create_button(self) -> Button:
        pass

    @abstractmethod
    def create_textbox(self) -> TextBox:
        pass

    @abstractmethod
    def create_checkbox(self) -> Checkbox:
        pass


class DarkThemeFactory(UIFactory):
    def create_button(self) -> Button:
        return DarkButton()

    def create_textbox(self) -> TextBox:
        return DarkTextBox()

    def create_checkbox(self) -> Checkbox:
        return DarkCheckbox()


class LightThemeFactory(UIFactory):
    def create_button(self) -> Button:
        return LightButton()

    def create_textbox(self) -> TextBox:
        return LightTextBox()

    def create_checkbox(self) -> Checkbox:
        return LightCheckbox()


def build_ui(factory: UIFactory):
    button = factory.create_button()
    textbox = factory.create_textbox()
    checkbox = factory.create_checkbox()
    return [button.render(), textbox.render(), checkbox.render()]


# ============================================================================
# EXERCISE 2: Pythonic Abstract Factory (Dict-based)
# ============================================================================
# Task: Rewrite the above using a dict-based approach.
#   - No ABC hierarchy needed
#   - Simple dataclasses or named tuples for widgets
#   - Dict mapping theme -> widget creators

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================
from dataclasses import dataclass


@dataclass
class Widget:
    widget_type: str
    theme: str
    style: dict

    def render(self):
        return f"[{self.theme} {self.widget_type}: {self.style}]"


THEMES = {
    "dark": {
        "button": lambda: Widget("Button", "Dark", {"bg": "#333", "fg": "white"}),
        "textbox": lambda: Widget("TextBox", "Dark", {"bg": "#222", "fg": "white"}),
        "checkbox": lambda: Widget("Checkbox", "Dark", {"accent": "cyan"}),
    },
    "light": {
        "button": lambda: Widget("Button", "Light", {"bg": "#fff", "fg": "black"}),
        "textbox": lambda: Widget("TextBox", "Light", {"bg": "#fafafa", "fg": "black"}),
        "checkbox": lambda: Widget("Checkbox", "Light", {"accent": "blue"}),
    },
}


def create_widget(theme, widget_type):
    theme_factories = THEMES.get(theme)
    if not theme_factories:
        raise ValueError(f"Unknown theme: {theme}")
    factory = theme_factories.get(widget_type)
    if not factory:
        raise ValueError(f"Unknown widget: {widget_type}")
    return factory()


def build_ui_pythonic(theme):
    return [create_widget(theme, wt) for wt in ["button", "textbox", "checkbox"]]


def _verify():
    """Self-verifying asserts of the reference solution's actual behavior."""
    # Exercise 1: each concrete factory produces a consistent family
    dark = DarkThemeFactory()
    assert isinstance(dark.create_button(), DarkButton)
    assert isinstance(dark.create_textbox(), DarkTextBox)
    assert isinstance(dark.create_checkbox(), DarkCheckbox)
    light = LightThemeFactory()
    assert isinstance(light.create_button(), LightButton)
    assert isinstance(light.create_textbox(), LightTextBox)
    assert isinstance(light.create_checkbox(), LightCheckbox)
    dark_ui = build_ui(dark)
    assert len(dark_ui) == 3 and all("Dark" in s for s in dark_ui)
    assert all("Light" in s for s in build_ui(light))

    # Exercise 2: dict-based factory yields the same family, no ABCs
    widgets = build_ui_pythonic("dark")
    assert [w.widget_type for w in widgets] == ["Button", "TextBox", "Checkbox"]
    assert all(w.theme == "Dark" for w in widgets)
    assert all(w.theme == "Light" for w in build_ui_pythonic("light"))
    assert create_widget("dark", "button").style == {"bg": "#333", "fg": "white"}
    try:
        create_widget("neon", "button")
        assert False, "expected ValueError for unknown theme"
    except ValueError:
        pass
    try:
        create_widget("dark", "slider")
        assert False, "expected ValueError for unknown widget"
    except ValueError:
        pass


if __name__ == "__main__":
    print("=== Exercise 1: Class-based Abstract Factory ===")
    for factory in [DarkThemeFactory(), LightThemeFactory()]:
        print(f"\n{factory.__class__.__name__}:")
        for widget_str in build_ui(factory):
            print(f"  {widget_str}")

    print("\n=== Exercise 2: Pythonic Dict-based Factory ===")
    for theme in ["dark", "light"]:
        print(f"\n{theme.title()} Theme:")
        for widget in build_ui_pythonic(theme):
            print(f"  {widget.render()}")

    _verify()
    print("[OK] exercise_day_13.py verification passed")
