"""
=============================================================================
MODULE 3.3: Composite Pattern
=============================================================================

INTENT: Compose objects into TREE structures to represent part-whole
        hierarchies. Composite lets clients treat individual objects and
        compositions of objects uniformly.

ANALOGY: A file system — a Directory can contain Files and other Directories.
         You can ask both for their size, count, etc.

WHEN TO USE:
  - Tree/hierarchical structures (menus, file systems, org charts)
  - Clients should treat leaves and containers the same way
  - Recursive structure where groups contain items AND subgroups

=============================================================================
1. THE CONCEPT
=============================================================================

Components:
  Component  → common interface for leaves and composites
  Leaf       → end object, no children
  Composite  → has children (both leaves and other composites)

WHY DO WE NEED THIS?
Without a common interface, every caller has to ask what it's holding:

    if isinstance(item, File):   total += item.size
    else:                        total += sum(walk(c) for c in item.children)

That isinstance ladder is not written once — it reappears in get_size(), in
display(), in a count(), in a search(). Each one re-implements the recursion,
and each one is a place to forget a case. Add a SymLink node and you edit all
of them.

Composite removes the question by making the tree answer it. Directory.
get_size() below just calls get_size() on each child and sums — it never
learns whether a child is a File or another Directory, because both are
FileSystemItem and both know their own size. The recursion lives in the
structure, once, and every new operation gets it for free.

The real design tension — worth naming, since interviewers push on it: where
do add() and remove() belong? Put them on the Component and every Leaf
inherits methods that make no sense (what does file.add(x) do?), but callers
can treat everything uniformly — GoF's "transparent" variant. Put them only
on the Composite, as this file does, and Leaf stays honest, but a caller
holding a FileSystemItem must narrow to Directory before it can add — "safe"
variant. There is no free option: you are choosing which lie to tell, uniform
interface or accurate interface.
"""

from abc import ABC, abstractmethod


class FileSystemItem(ABC):
    """Component — common interface."""
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def get_size(self) -> int:
        pass

    @abstractmethod
    def display(self, indent: int = 0) -> str:
        pass


class File(FileSystemItem):
    """Leaf — no children."""
    def __init__(self, name: str, size: int):
        super().__init__(name)
        self._size = size

    def get_size(self) -> int:
        return self._size

    def display(self, indent=0):
        return f"{'  ' * indent}📄 {self.name} ({self._size}B)"


class Directory(FileSystemItem):
    """Composite — contains children (files AND directories)."""
    def __init__(self, name: str):
        super().__init__(name)
        self._children: list[FileSystemItem] = []

    def add(self, item: FileSystemItem) -> "Directory":
        self._children.append(item)
        return self

    def remove(self, item: FileSystemItem):
        self._children.remove(item)

    def get_size(self) -> int:
        """Recursively calculates total size."""
        return sum(child.get_size() for child in self._children)

    def display(self, indent=0):
        lines = [f"{'  ' * indent}📁 {self.name}/"]
        for child in self._children:
            lines.append(child.display(indent + 1))
        return "\n".join(lines)


"""
=============================================================================
2. USAGE — Client Treats All Items Uniformly
=============================================================================
"""


def print_info(item: FileSystemItem):
    """Works with BOTH files and directories — uniform treatment."""
    print(f"{item.name}: {item.get_size()} bytes")


"""
=============================================================================
3. REAL-WORLD EXAMPLE: Menu System
=============================================================================
"""


class MenuComponent(ABC):
    def __init__(self, name: str):
        self.name = name

    @abstractmethod
    def display(self, indent: int = 0) -> str: pass

    @abstractmethod
    def find(self, name: str) -> list: pass


class MenuItem(MenuComponent):
    """Leaf: clickable menu item."""
    def __init__(self, name: str, action: str, shortcut: str = ""):
        super().__init__(name)
        self.action = action
        self.shortcut = shortcut

    def display(self, indent=0):
        sc = f" ({self.shortcut})" if self.shortcut else ""
        return f"{'  ' * indent}• {self.name}{sc}"

    def find(self, name):
        return [self] if name.lower() in self.name.lower() else []


class SubMenu(MenuComponent):
    """Composite: contains items and sub-menus."""
    def __init__(self, name: str):
        super().__init__(name)
        self._items: list[MenuComponent] = []

    def add(self, item: MenuComponent) -> "SubMenu":
        self._items.append(item)
        return self

    def display(self, indent=0):
        lines = [f"{'  ' * indent}▸ {self.name}"]
        for item in self._items:
            lines.append(item.display(indent + 1))
        return "\n".join(lines)

    def find(self, name):
        results = []
        if name.lower() in self.name.lower():
            results.append(self)
        for item in self._items:
            results.extend(item.find(name))
        return results


"""
=============================================================================
4. REAL-WORLD EXAMPLE: Organization / Pricing
=============================================================================
"""


class PriceComponent(ABC):
    @abstractmethod
    def total_price(self) -> float: pass

    @abstractmethod
    def description(self, indent: int = 0) -> str: pass


class Product(PriceComponent):
    def __init__(self, name: str, price: float):
        self.name = name
        self.price = price

    def total_price(self):
        return self.price

    def description(self, indent=0):
        return f"{'  ' * indent}{self.name}: ${self.price:.2f}"


class Bundle(PriceComponent):
    def __init__(self, name: str, discount: float = 0):
        self.name = name
        self._items: list[PriceComponent] = []
        self._discount = discount

    def add(self, item: PriceComponent) -> "Bundle":
        self._items.append(item)
        return self

    def total_price(self):
        subtotal = sum(item.total_price() for item in self._items)
        return subtotal * (1 - self._discount)

    def description(self, indent=0):
        discount_str = f" (-{self._discount*100:.0f}%)" if self._discount else ""
        lines = [f"{'  ' * indent}📦 {self.name}{discount_str}: ${self.total_price():.2f}"]
        for item in self._items:
            lines.append(item.description(indent + 1))
        return "\n".join(lines)


"""
=============================================================================
5. PYTHON-SPECIFIC: Simplified with __iter__
=============================================================================
"""


class SimpleComposite:
    """Pythonic composite using duck typing and __iter__."""
    def __init__(self, name, children=None, value=0):
        self.name = name
        self.children = children or []
        self.value = value

    def total(self):
        return self.value + sum(c.total() for c in self.children)

    def __iter__(self):
        yield self
        for child in self.children:
            yield from child    # recursive iteration


"""
=============================================================================
6. COMPOSITE PATTERN RULES
=============================================================================

1. Component defines the UNIFORM interface (get_size, display, etc.)
2. Leaf implements Component for terminal nodes
3. Composite implements Component + manages children
4. Composite delegates to children recursively
5. Client code works with Component, not Leaf/Composite specifically

TRADE-OFFS:
  ✅ Uniform treatment of individual and composite objects
  ✅ Easy to add new component types
  ✅ Natural for tree/hierarchical data
  ❌ Can be hard to restrict which children a composite accepts
  ❌ Type safety — leaf shouldn't have add/remove, but Component might


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Composite = tree structure with uniform interface for leaves and groups
2. Composites delegate operations recursively to children
3. Clients don't need to know if they're working with a leaf or composite
4. Common uses: file systems, menus, UI widgets, pricing, org charts
5. Python's duck typing + generators make composites very natural
"""

if __name__ == "__main__":
    print("=== File System ===")
    root = Directory("project")
    src = Directory("src")
    src.add(File("main.py", 1200))
    src.add(File("utils.py", 800))
    tests = Directory("tests")
    tests.add(File("test_main.py", 600))
    root.add(src)
    root.add(tests)
    root.add(File("README.md", 200))

    print(root.display())
    print(f"\nTotal size: {root.get_size()} bytes")

    print("\n=== Menu System ===")
    file_menu = SubMenu("File")
    file_menu.add(MenuItem("New", "new_file", "Ctrl+N"))
    file_menu.add(MenuItem("Open", "open_file", "Ctrl+O"))
    file_menu.add(MenuItem("Save", "save_file", "Ctrl+S"))

    edit_menu = SubMenu("Edit")
    edit_menu.add(MenuItem("Copy", "copy", "Ctrl+C"))
    edit_menu.add(MenuItem("Paste", "paste", "Ctrl+V"))

    find_submenu = SubMenu("Find")
    find_submenu.add(MenuItem("Find in File", "find", "Ctrl+F"))
    find_submenu.add(MenuItem("Find in Project", "find_all", "Ctrl+Shift+F"))
    edit_menu.add(find_submenu)

    menubar = SubMenu("Menu Bar")
    menubar.add(file_menu)
    menubar.add(edit_menu)
    print(menubar.display())

    print(f"\nSearch 'find': {[m.name for m in menubar.find('find')]}")

    print("\n=== Product Bundles ===")
    laptop = Product("Laptop", 999.99)
    mouse = Product("Mouse", 29.99)
    keyboard = Product("Keyboard", 79.99)

    accessories = Bundle("Accessories Bundle", discount=0.10)
    accessories.add(mouse)
    accessories.add(keyboard)

    total_bundle = Bundle("Complete Setup", discount=0.05)
    total_bundle.add(laptop)
    total_bundle.add(accessories)

    print(total_bundle.description())

# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Composite: tree structures where leaves and
#   composites share one interface
#   https://refactoring.guru/design-patterns/composite
# - SourceMaking -- Composite: part-whole hierarchies
#   https://sourcemaking.com/design_patterns/composite
# - GoF, "Design Patterns" -- Composite (Structural)
# =============================================================================
