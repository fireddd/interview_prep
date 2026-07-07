"""
Module 2.3: Builder Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: When should you use the Builder pattern?
# A) When a class has a simple constructor
# B) When constructing complex objects with many optional parameters
# C) When you need a singleton
# D) When cloning objects

# Q2: In Python, what often replaces the Builder pattern?
# A) Metaclasses
# B) **kwargs, dataclasses, or default parameters
# C) Generators
# D) Decorators

# Q3: What is a "fluent interface"?
# A) An interface that uses fluids
# B) Method chaining where each method returns self
# C) A fast interface
# D) An interface with one method

# Q4: What does builder.build() typically do?
# A) Destroys the builder
# B) Returns the final constructed object
# C) Prints the object
# D) Saves to database

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Builder is for complex objects with many optional parts
# Q2: B — Python's default args and dataclasses reduce need for Builder
# Q3: B — Fluent interface = method chaining returning self
# Q4: B — build() returns the final constructed object


# ============================================================================
# EXERCISE 1: SQL Query Builder
# ============================================================================
# Task: Build a QueryBuilder with fluent API:
#   - .select("col1", "col2")
#   - .from_table("users")
#   - .where("age > 18")
#   - .where("country = 'US'")  — multiple wheres = AND
#   - .order_by("name")
#   - .limit(10)
#   - .build() returns the SQL string

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

class QueryBuilder:
    def __init__(self):
        self._select_cols = ["*"]
        self._table = None
        self._conditions = []
        self._order = None
        self._limit_val = None

    def select(self, *columns):
        self._select_cols = list(columns)
        return self

    def from_table(self, table):
        self._table = table
        return self

    def where(self, condition):
        self._conditions.append(condition)
        return self

    def order_by(self, column, desc=False):
        self._order = f"{column} DESC" if desc else column
        return self

    def limit(self, count):
        self._limit_val = count
        return self

    def build(self):
        if not self._table:
            raise ValueError("Table name is required")

        parts = [f"SELECT {', '.join(self._select_cols)}"]
        parts.append(f"FROM {self._table}")

        if self._conditions:
            parts.append(f"WHERE {' AND '.join(self._conditions)}")

        if self._order:
            parts.append(f"ORDER BY {self._order}")

        if self._limit_val:
            parts.append(f"LIMIT {self._limit_val}")

        return " ".join(parts)


# ============================================================================
# EXERCISE 2: HTML Builder
# ============================================================================
# Task: Build an HTML element builder:
#   - .tag("div")
#   - .attr("class", "container")
#   - .attr("id", "main")
#   - .text("Hello World")
#   - .child(another_builder)
#   - .build() returns HTML string

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class HTMLBuilder:
    def __init__(self):
        self._tag_name = "div"
        self._attributes = {}
        self._children = []
        self._text = ""

    def tag(self, name):
        self._tag_name = name
        return self

    def attr(self, key, value):
        self._attributes[key] = value
        return self

    def text(self, content):
        self._text = content
        return self

    def child(self, child_builder):
        self._children.append(child_builder)
        return self

    def build(self, indent=0):
        attrs = ""
        if self._attributes:
            attrs = " " + " ".join(f'{k}="{v}"' for k, v in self._attributes.items())

        prefix = "  " * indent
        if not self._children and not self._text:
            return f"{prefix}<{self._tag_name}{attrs} />"

        parts = [f"{prefix}<{self._tag_name}{attrs}>"]

        if self._text:
            parts.append(f"{prefix}  {self._text}")

        for child in self._children:
            parts.append(child.build(indent + 1))

        parts.append(f"{prefix}</{self._tag_name}>")
        return "\n".join(parts)


# ============================================================================
# EXERCISE 3: Pythonic Builder with dataclass + kwargs
# ============================================================================
# Task: Show how Python's dataclass + defaults can replace Builder
#   - Create an HttpRequest dataclass with method, url, headers, body, timeout
#   - All optional except url
#   - Compare verbosity with a Builder approach

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 3
# ============================================================================
from dataclasses import dataclass, field


@dataclass
class HttpRequest:
    url: str
    method: str = "GET"
    headers: dict = field(default_factory=dict)
    body: str | None = None
    timeout: int = 30
    retries: int = 0

    def __str__(self):
        parts = [f"{self.method} {self.url}"]
        for k, v in self.headers.items():
            parts.append(f"  {k}: {v}")
        if self.body:
            parts.append(f"  Body: {self.body[:50]}...")
        parts.append(f"  Timeout: {self.timeout}s, Retries: {self.retries}")
        return "\n".join(parts)


def _verify():
    """Self-verifying asserts of the reference solution's actual behavior."""
    # Exercise 1: fluent SQL builder produces the exact expected string
    q = (
        QueryBuilder()
        .select("name", "email", "age")
        .from_table("users")
        .where("age > 18")
        .where("country = 'US'")
        .order_by("name")
        .limit(10)
        .build()
    )
    assert q == (
        "SELECT name, email, age FROM users "
        "WHERE age > 18 AND country = 'US' ORDER BY name LIMIT 10"
    )
    assert QueryBuilder().from_table("products").build() == "SELECT * FROM products"
    assert QueryBuilder().from_table("t").order_by("x", desc=True).build().endswith("ORDER BY x DESC")
    try:
        QueryBuilder().select("a").build()
        assert False, "expected ValueError when table is missing"
    except ValueError:
        pass

    # Exercise 2: HTML builder — leaf self-closes, nesting renders children
    assert HTMLBuilder().tag("br").build() == "<br />"
    html = (
        HTMLBuilder()
        .tag("div")
        .attr("class", "container")
        .child(HTMLBuilder().tag("p").text("hi"))
        .build()
    )
    assert '<div class="container">' in html
    assert "  <p>" in html and "    hi" in html
    assert "  </p>" in html and html.endswith("</div>")

    # Exercise 3: dataclass replaces the builder with defaults + independent mutables
    r1 = HttpRequest("https://x")
    assert (r1.method, r1.timeout, r1.retries, r1.headers, r1.body) == ("GET", 30, 0, {}, None)
    r2 = HttpRequest("https://x", method="POST", timeout=60, retries=3)
    assert (r2.method, r2.timeout, r2.retries) == ("POST", 60, 3)
    assert HttpRequest("a").headers is not HttpRequest("b").headers


if __name__ == "__main__":
    print("=== Exercise 1: SQL Query Builder ===")
    query = (
        QueryBuilder()
        .select("name", "email", "age")
        .from_table("users")
        .where("age > 18")
        .where("country = 'US'")
        .order_by("name")
        .limit(10)
        .build()
    )
    print(query)

    simple = QueryBuilder().from_table("products").build()
    print(simple)

    print("\n=== Exercise 2: HTML Builder ===")
    html = (
        HTMLBuilder()
        .tag("div")
        .attr("class", "container")
        .child(
            HTMLBuilder()
            .tag("h1")
            .text("Welcome")
        )
        .child(
            HTMLBuilder()
            .tag("p")
            .attr("class", "intro")
            .text("This is a paragraph")
        )
        .build()
    )
    print(html)

    print("\n=== Exercise 3: Pythonic dataclass (no Builder needed) ===")
    req1 = HttpRequest("https://api.example.com/users")
    req2 = HttpRequest(
        url="https://api.example.com/users",
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": "Bearer token"},
        body='{"name": "Alice"}',
        timeout=60,
        retries=3,
    )
    print(req1)
    print()
    print(req2)

    _verify()
    print("[OK] exercise_day_14.py verification passed")
