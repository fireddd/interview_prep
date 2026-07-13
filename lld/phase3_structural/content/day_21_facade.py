"""
=============================================================================
MODULE 3.5: Facade Pattern
=============================================================================

INTENT: Provide a unified, simplified interface to a set of interfaces
        in a complex subsystem. Facade defines a higher-level interface
        that makes the subsystem easier to use.

ANALOGY: A hotel concierge — you say "book a trip" and they handle flights,
         hotels, car rental, restaurants. You don't deal with each service.

WHEN TO USE:
  - Subsystem has many classes and the interaction is complex
  - You want a simple interface for the most common use cases
  - You want to decouple clients from subsystem internals
  - Layering: each layer has a facade as its entry point

=============================================================================
1. THE PROBLEM — Complex Subsystem
=============================================================================
"""


class CPU:
    def freeze(self): return "CPU frozen"
    def jump(self, addr): return f"CPU jumped to {addr}"
    def execute(self): return "CPU executing"


class Memory:
    def load(self, addr, data): return f"Memory loaded {data} at {addr}"


class HardDrive:
    def read(self, sector, size): return f"HD read {size}B from sector {sector}"


class GPU:
    def initialize(self): return "GPU initialized"
    def render(self): return "GPU rendering"


"""
Without facade, booting a computer requires:
  cpu = CPU()
  mem = Memory()
  hd = HardDrive()
  gpu = GPU()
  cpu.freeze()
  boot_data = hd.read(0, 1024)
  mem.load(0x0000, boot_data)
  gpu.initialize()
  cpu.jump(0x0000)
  cpu.execute()

Too much detail for the caller!


=============================================================================
2. FACADE — Simplified Interface
=============================================================================
"""


class ComputerFacade:
    """Simple interface — hides all the complexity."""
    def __init__(self):
        self._cpu = CPU()
        self._memory = Memory()
        self._hd = HardDrive()
        self._gpu = GPU()

    def start(self) -> list[str]:
        steps = []
        steps.append(self._cpu.freeze())
        boot_data = self._hd.read(0, 1024)
        steps.append(boot_data)
        steps.append(self._memory.load(0x0000, boot_data))
        steps.append(self._gpu.initialize())
        steps.append(self._cpu.jump(0x0000))
        steps.append(self._cpu.execute())
        return steps

    def shutdown(self) -> str:
        return "Computer shut down gracefully"


# Client: computer = ComputerFacade(); computer.start()
# That's it! No need to know about CPU, Memory, HD, GPU.


"""
=============================================================================
3. REAL-WORLD: E-Commerce Order Facade
=============================================================================
"""


class InventoryService:
    def check_stock(self, product_id):
        print(f"  [Inventory] Checking stock for {product_id}")
        return True

    def reserve(self, product_id, qty):
        print(f"  [Inventory] Reserved {qty}x {product_id}")


class PaymentService:
    def validate_card(self, card_number):
        print(f"  [Payment] Card validated: ***{card_number[-4:]}")
        return True

    def charge(self, amount):
        print(f"  [Payment] Charged ${amount:.2f}")
        return "TXN-12345"


class ShippingService:
    def calculate_cost(self, address):
        print(f"  [Shipping] Cost for {address['city']}: $5.99")
        return 5.99

    def create_shipment(self, order_id, address):
        print(f"  [Shipping] Shipment created for order {order_id}")
        return "SHIP-789"


class NotificationService:
    def send_confirmation(self, email, order_id):
        print(f"  [Notify] Confirmation sent to {email}")


class OrderFacade:
    """Simplifies the multi-step order process."""
    def __init__(self):
        self._inventory = InventoryService()
        self._payment = PaymentService()
        self._shipping = ShippingService()
        self._notifications = NotificationService()

    def place_order(self, product_id, qty, card_number, address, email):
        if not self._inventory.check_stock(product_id):
            raise ValueError("Out of stock")

        self._inventory.reserve(product_id, qty)

        if not self._payment.validate_card(card_number):
            raise ValueError("Invalid card")

        shipping_cost = self._shipping.calculate_cost(address)
        total = qty * 29.99 + shipping_cost

        txn_id = self._payment.charge(total)
        ship_id = self._shipping.create_shipment(txn_id, address)
        self._notifications.send_confirmation(email, txn_id)

        return {"transaction": txn_id, "shipment": ship_id, "total": total}


"""
=============================================================================
4. FACADE DOES NOT HIDE — IT SIMPLIFIES
=============================================================================

IMPORTANT: Facade doesn't prevent direct subsystem access.
  - It provides a CONVENIENT default interface
  - Power users can still access subsystem classes directly
  - Facade is optional, not a wall

  # Simple use → facade
  order = OrderFacade()
  order.place_order(...)

  # Advanced use → direct access
  inv = InventoryService()
  inv.check_stock("PROD-1")


=============================================================================
THE GOTCHA — the Facade that rots into a God Object
=============================================================================

THE FAILURE MODE:
  A Facade starts honest: `place_order` above just calls the subsystem services
  in the right order and hands back the result. But facades sit at the most
  convenient place in the codebase — the one entry point everyone already imports
  — so pressure accumulates to "just add the logic here." Tax math creeps in.
  Then a discount engine. Then retry-and-refund rules, then the fraud checks the
  PaymentService "should" have done. Six months later `OrderFacade` is 800 lines,
  the subsystem services are anemic data-holders, and every feature touches this
  one class. That is the anti-pattern: the Facade has degraded into a GOD OBJECT
  — a leaky orchestrator that no longer simplifies the subsystem, it IS the
  subsystem, badly.

WHY IT'S SEDUCTIVE (and why it's wrong):
  Adding the code to the facade "works" and is right there. But a facade's job is
  to be a THIN, forgettable convenience layer. The instant it holds business
  rules, you've lost the property that made it worth having: you could delete the
  facade and still reach the subsystem directly (section 4 above). If deleting
  the facade would delete behavior that lives nowhere else, it isn't a facade
  anymore — it's a swollen middle where logic goes to hide from tests.

THE LINE THAT KEEPS IT THIN — coordinate, don't implement:
  A method on a facade should read as a SHORT SCRIPT of calls to subsystem
  objects — sequencing, passing results along, translating one simplified call
  into several. Every real decision (how tax is computed, when to retry a
  charge, what "in stock" means) belongs to a subsystem class. Concretely:

    ✅ facade: `total = qty * price + self._shipping.calculate_cost(addr)`
       — it ASKS shipping for the cost; shipping owns the how.
    ❌ facade: 40 lines computing shipping tiers, zones, and surcharges inline
       — that logic belongs in ShippingService; the facade should only call it.

  Litmus test: if a subsystem service is anemic (just getters/setters) while the
  facade is fat, the logic is in the wrong place — push it DOWN into the service.
  A facade delegates and orchestrates; it must not be the thing that KNOWS.


=============================================================================
5. FACADE vs ADAPTER vs MEDIATOR
=============================================================================

| Pattern  | Intent                                    |
|----------|-------------------------------------------|
| Facade   | Simplify complex subsystem for clients    |
| Adapter  | Make incompatible interface compatible     |
| Mediator | Coordinate communication between objects  |

Facade: "I'll handle the complexity for you"
Adapter: "I'll translate between you two"
Mediator: "I'll coordinate between many objects"


=============================================================================
6. PYTHON FACADE — Often Just a Function
=============================================================================
"""


def quick_order(product_id, email):
    """Function-level facade — simplest possible interface."""
    facade = OrderFacade()
    return facade.place_order(
        product_id=product_id,
        qty=1,
        card_number="4111111111111111",
        address={"city": "NYC", "zip": "10001"},
        email=email,
    )


"""
In Python, facades are often:
  - A function that orchestrates a complex workflow
  - A class with 1-3 high-level methods
  - A module that re-exports the key classes from a package

Example of module facade:
  # mylib/__init__.py
  from mylib.core import Client
  from mylib.auth import login
  from mylib.utils import format_response
  # Users just: from mylib import Client, login


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Facade provides a simple interface to a complex subsystem
2. It doesn't hide the subsystem — just makes common use cases easy
3. Reduces coupling — clients depend on facade, not subsystem internals
4. In Python, a function can serve as a facade (not always a class)
5. Common uses: SDKs, libraries, service layers, workflow orchestration
"""

if __name__ == "__main__":
    print("=== Computer Facade ===")
    pc = ComputerFacade()
    for step in pc.start():
        print(f"  {step}")

    print(f"\n=== Order Facade ===")
    result = OrderFacade().place_order(
        product_id="PROD-1",
        qty=2,
        card_number="4111111111111111",
        address={"city": "NYC", "zip": "10001"},
        email="alice@example.com",
    )
    print(f"\n  Result: {result}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Facade: one simple entry point over a complex
#   subsystem
#   https://refactoring.guru/design-patterns/facade
# - SourceMaking -- Facade: structure and real-world analogies
#   https://sourcemaking.com/design_patterns/facade
# - GoF, "Design Patterns" -- Facade (Structural)
# =============================================================================
