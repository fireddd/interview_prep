"""
=============================================================================
MODULE 2.2: Abstract Factory Pattern
=============================================================================

INTENT: Provide an interface for creating FAMILIES of related objects
        without specifying their concrete classes.

KEY DIFFERENCE FROM FACTORY METHOD:
  Factory Method   → creates ONE product
  Abstract Factory → creates a FAMILY of related products

WHEN TO USE:
  - You have families of related objects that must be used together
  - You want to enforce that "light theme button + light theme text" go together
  - You need to swap entire product families at once

=============================================================================
1. THE CONCEPT — Product Families
=============================================================================

Imagine a UI toolkit with two themes:
  Light theme: LightButton, LightTextField, LightMenu
  Dark theme:  DarkButton, DarkTextField, DarkMenu

These are FAMILIES — you don't want LightButton with DarkTextField.
Abstract Factory ensures consistent families.

WHY DO WE NEED THIS?
Nothing stops you from calling the constructors directly — and that's exactly
the problem. Each call site picks each product on its own, so the theme choice
gets re-decided in a dozen places (`LightButton() if theme == "light" else
DarkButton()`, then again for the text field, then again for the menu). Two
things go wrong. A new theme means editing every one of those sites. And
nothing in the type system prevents `LightButton()` sitting next to
`DarkTextField()` — the inconsistent UI is a perfectly legal program that
fails only when someone looks at it.

Abstract Factory makes the FAMILY the unit of choice instead of the product.
You pick a UIFactory once, and it is the single object that decides all three
products; a mismatched pair becomes unrepresentable rather than merely
discouraged. Client code drops to `factory.create_button()` and never names a
concrete class at all.

Know the price, because it's the standard follow-up question: this trade is
asymmetric. A new FAMILY is cheap — one new UIFactory subclass, nothing else
moves. A new PRODUCT is expensive — adding a Checkbox to the family means a
new `create_checkbox()` on UIFactory and on *every* existing factory. Easy to
add families, hard to add products. Reach for this only when the family axis
is the one that actually grows.
"""

from abc import ABC, abstractmethod


# --- Product interfaces ---

class Button(ABC):
    @abstractmethod
    def render(self) -> str: pass


class TextField(ABC):
    @abstractmethod
    def render(self) -> str: pass


class Menu(ABC):
    @abstractmethod
    def render(self) -> str: pass


# --- Light family ---

class LightButton(Button):
    def render(self): return "[Light Button]"


class LightTextField(TextField):
    def render(self): return "[Light TextField]"


class LightMenu(Menu):
    def render(self): return "[Light Menu]"


# --- Dark family ---

class DarkButton(Button):
    def render(self): return "[[Dark Button]]"


class DarkTextField(TextField):
    def render(self): return "[[Dark TextField]]"


class DarkMenu(Menu):
    def render(self): return "[[Dark Menu]]"


"""
=============================================================================
2. CLASSIC ABSTRACT FACTORY (GoF)
=============================================================================
"""


class UIFactory(ABC):
    """Abstract Factory — defines methods for each product in the family."""
    @abstractmethod
    def create_button(self) -> Button: pass

    @abstractmethod
    def create_text_field(self) -> TextField: pass

    @abstractmethod
    def create_menu(self) -> Menu: pass


class LightThemeFactory(UIFactory):
    def create_button(self): return LightButton()
    def create_text_field(self): return LightTextField()
    def create_menu(self): return LightMenu()


class DarkThemeFactory(UIFactory):
    def create_button(self): return DarkButton()
    def create_text_field(self): return DarkTextField()
    def create_menu(self): return DarkMenu()


class Application:
    """Client code — works with ANY factory, doesn't know concrete types."""
    def __init__(self, factory: UIFactory):
        self._button = factory.create_button()
        self._text_field = factory.create_text_field()
        self._menu = factory.create_menu()

    def render(self):
        return f"{self._button.render()} {self._text_field.render()} {self._menu.render()}"


"""
=============================================================================
3. PYTHONIC ABSTRACT FACTORY — Simpler Approaches
=============================================================================

APPROACH 1: Dict of dicts (simple, extensible)
"""

THEMES = {
    "light": {
        "button": LightButton,
        "text_field": LightTextField,
        "menu": LightMenu,
    },
    "dark": {
        "button": DarkButton,
        "text_field": DarkTextField,
        "menu": DarkMenu,
    },
}


def create_ui(theme: str) -> dict:
    family = THEMES.get(theme)
    if not family:
        raise ValueError(f"Unknown theme: {theme}")
    return {name: cls() for name, cls in family.items()}


"""
APPROACH 2: Dataclass factory
"""

from dataclasses import dataclass


@dataclass
class ThemeConfig:
    button_cls: type[Button]
    text_field_cls: type[TextField]
    menu_cls: type[Menu]

    def create_button(self) -> Button:
        return self.button_cls()

    def create_text_field(self) -> TextField:
        return self.text_field_cls()

    def create_menu(self) -> Menu:
        return self.menu_cls()


LIGHT = ThemeConfig(LightButton, LightTextField, LightMenu)
DARK = ThemeConfig(DarkButton, DarkTextField, DarkMenu)


"""
=============================================================================
4. REAL-WORLD EXAMPLE: Cross-Platform Payments
=============================================================================
"""


class PaymentProcessor(ABC):
    @abstractmethod
    def charge(self, amount: float) -> str: pass


class RefundProcessor(ABC):
    @abstractmethod
    def refund(self, transaction_id: str) -> str: pass


class ReceiptGenerator(ABC):
    @abstractmethod
    def generate(self, amount: float) -> str: pass


class StripePayment(PaymentProcessor):
    def charge(self, amount): return f"Stripe charge: ${amount}"


class StripeRefund(RefundProcessor):
    def refund(self, txn_id): return f"Stripe refund: {txn_id}"


class StripeReceipt(ReceiptGenerator):
    def generate(self, amount): return f"Stripe receipt: ${amount}"


class PayPalPayment(PaymentProcessor):
    def charge(self, amount): return f"PayPal charge: ${amount}"


class PayPalRefund(RefundProcessor):
    def refund(self, txn_id): return f"PayPal refund: {txn_id}"


class PayPalReceipt(ReceiptGenerator):
    def generate(self, amount): return f"PayPal receipt: ${amount}"


class PaymentFactory(ABC):
    @abstractmethod
    def create_processor(self) -> PaymentProcessor: pass
    @abstractmethod
    def create_refund(self) -> RefundProcessor: pass
    @abstractmethod
    def create_receipt(self) -> ReceiptGenerator: pass


class StripeFactory(PaymentFactory):
    def create_processor(self): return StripePayment()
    def create_refund(self): return StripeRefund()
    def create_receipt(self): return StripeReceipt()


class PayPalFactory(PaymentFactory):
    def create_processor(self): return PayPalPayment()
    def create_refund(self): return PayPalRefund()
    def create_receipt(self): return PayPalReceipt()


class CheckoutService:
    def __init__(self, factory: PaymentFactory):
        self._processor = factory.create_processor()
        self._receipt = factory.create_receipt()

    def checkout(self, amount):
        result = self._processor.charge(amount)
        receipt = self._receipt.generate(amount)
        return f"{result}\n{receipt}"


"""
=============================================================================
5. ABSTRACT FACTORY vs FACTORY METHOD vs SIMPLE FACTORY
=============================================================================

| Pattern          | Creates         | Varies by             |
|------------------|-----------------|-----------------------|
| Simple Factory   | ONE product     | Type parameter        |
| Factory Method   | ONE product     | Subclass override     |
| Abstract Factory | FAMILY of products | Factory implementation|

Use Abstract Factory when:
  ✅ Products come in families that must be consistent
  ✅ You swap entire families at once (theme, platform, provider)
  ✅ Adding a family = adding a new factory (OCP-compliant)

Don't use when:
  ❌ Products are independent (no family relationship)
  ❌ Only one product type
  ❌ Simple creation without consistency requirements


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Abstract Factory creates FAMILIES of related objects
2. Ensures consistency — all products from the same family
3. Adding a new family = new factory class (no existing code changes)
4. Pythonic: dict-of-classes or dataclass-based config is often simpler
5. Real-world: payment providers, UI themes, database dialects
"""

if __name__ == "__main__":
    print("=== Classic Abstract Factory ===")
    for factory in [LightThemeFactory(), DarkThemeFactory()]:
        app = Application(factory)
        print(f"  {app.render()}")

    print("\n=== Dict-based Factory ===")
    for theme in ["light", "dark"]:
        ui = create_ui(theme)
        rendered = " ".join(w.render() for w in ui.values())
        print(f"  {theme}: {rendered}")

    print("\n=== Payment Factory ===")
    for factory in [StripeFactory(), PayPalFactory()]:
        svc = CheckoutService(factory)
        print(f"  {svc.checkout(49.99)}")
        print()

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Abstract Factory: families of related products
#   created through one interface
#   https://refactoring.guru/design-patterns/abstract-factory
# - SourceMaking -- Abstract Factory: the kit metaphor and structure
#   https://sourcemaking.com/design_patterns/abstract_factory
# - GoF, "Design Patterns" -- Abstract Factory (Creational)
# =============================================================================
