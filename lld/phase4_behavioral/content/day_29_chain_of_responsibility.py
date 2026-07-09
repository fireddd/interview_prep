"""
=============================================================================
MODULE 4.6: Chain of Responsibility Pattern
=============================================================================

INTENT: Avoid coupling the sender of a request to its receiver by giving
        more than one object a chance to handle the request. Chain the
        receiving objects and pass the request along the chain until one
        handles it.

ANALOGY: Customer support escalation — Level 1 tries first, if they can't
         help, it goes to Level 2, then Level 3, then manager.

WHEN TO USE:
  - Multiple handlers can process a request
  - The handler isn't known in advance
  - Handlers can be added/removed/reordered dynamically
  - Request processing pipeline (middleware, filters)

=============================================================================
1. CLASSIC CHAIN OF RESPONSIBILITY
=============================================================================

WHY DO WE NEED THIS?
Start where everyone starts — one function with the checks in a row:

    def validate(request):
        if "spam" in request["body"]: return "blocked: spam"
        if not request["authenticated"]: return "blocked: auth"
        if count > MAX: return "blocked: rate limit"

It works, and it is rigid in three specific ways. The ORDER is compiled in, so
running auth before spam means editing the function. The SET is compiled in,
so an internal route that should skip rate limiting has no way to say so
except another flag. And there is nowhere to keep per-check state —
RateLimitFilter below needs a counter of its own, and a shared function has to
smuggle it in via a global or a closure.

Chain of Responsibility makes each check an object. It owns its own state
(look at RateLimitFilter._count), and the order becomes data you assemble at
runtime rather than text in a source file: `spam.set_next(auth).set_next(rate)`
builds one pipeline, and a different route builds a different one from the same
parts.

The convention that makes it work is in process()'s return type, and it is the
whole contract: return None to mean "not mine — pass it along", return
non-None to mean "handled — stop here." Because every handler obeys that,
handle() in the base class can be written exactly once and no subclass ever
touches traversal again.

Now the sharp edge. Follow handle() to the end: if no handler claims the
request and there is no next link, it returns None. A caller that reads None
as "nothing objected, therefore allow" has just built a filter chain that
FAILS OPEN — misconfigure the chain, or drop the auth link, and everything
sails through. Decide default-allow versus default-deny on purpose, and if it
is a security chain, terminate it with a handler that denies.
"""

from abc import ABC, abstractmethod
from typing import Any, Optional


class Handler(ABC):
    def __init__(self):
        self._next: Optional["Handler"] = None

    def set_next(self, handler: "Handler") -> "Handler":
        self._next = handler
        return handler    # for chaining: h1.set_next(h2).set_next(h3)

    def handle(self, request: dict) -> Optional[str]:
        result = self.process(request)
        if result is not None:
            return result
        if self._next:
            return self._next.handle(request)
        return None

    @abstractmethod
    def process(self, request: dict) -> Optional[str]:
        """Return a result to handle, or None to pass along."""
        pass


class SpamFilter(Handler):
    def process(self, request):
        if "spam" in request.get("body", "").lower():
            return f"🚫 Blocked by SpamFilter: contains spam"
        return None


class AuthFilter(Handler):
    def process(self, request):
        if not request.get("authenticated"):
            return f"🔒 Blocked by AuthFilter: not authenticated"
        return None


class RateLimitFilter(Handler):
    def __init__(self, max_requests=5):
        super().__init__()
        self._count = 0
        self._max = max_requests

    def process(self, request):
        self._count += 1
        if self._count > self._max:
            return f"⏱️ Blocked by RateLimit: exceeded {self._max} requests"
        return None


class RequestHandler(Handler):
    def process(self, request):
        return f"✅ Request processed: {request.get('body', '')}"


"""
=============================================================================
2. PYTHONIC CHAIN — List of Handlers
=============================================================================

Instead of linked list, use a Python list:
"""


class Pipeline:
    def __init__(self):
        self._handlers: list = []

    def add(self, handler):
        self._handlers.append(handler)
        return self

    def process(self, request: dict) -> Optional[str]:
        for handler in self._handlers:
            result = handler(request)
            if result is not None:
                return result
        return None


def spam_check(request):
    if "spam" in request.get("body", "").lower():
        return "🚫 Spam detected"
    return None


def auth_check(request):
    if not request.get("authenticated"):
        return "🔒 Not authenticated"
    return None


def size_check(request):
    if len(request.get("body", "")) > 1000:
        return "📏 Message too large"
    return None


"""
=============================================================================
3. MIDDLEWARE PATTERN (Web Framework Style)
=============================================================================

Express/Django/FastAPI middleware IS Chain of Responsibility:
"""


class Middleware:
    """Each middleware can modify request, response, or short-circuit."""
    def __init__(self):
        self._middlewares: list = []

    def use(self, middleware_fn):
        self._middlewares.append(middleware_fn)
        return self

    def handle(self, request: dict) -> dict:
        response = {"status": 200, "body": ""}

        for mw in self._middlewares:
            result = mw(request, response)
            if result is False:
                return response
        return response


def logging_middleware(request, response):
    print(f"  [MW] {request.get('method', 'GET')} {request.get('path', '/')}")
    return True


def cors_middleware(request, response):
    response["headers"] = {"Access-Control-Allow-Origin": "*"}
    return True


def auth_middleware(request, response):
    if not request.get("token"):
        response["status"] = 401
        response["body"] = "Unauthorized"
        return False  # short-circuit
    return True


"""
=============================================================================
4. REAL-WORLD: Support Ticket Escalation
=============================================================================
"""


class SupportLevel(ABC):
    def __init__(self, name: str, max_priority: int):
        self._name = name
        self._max_priority = max_priority
        self._next: Optional["SupportLevel"] = None

    def set_next(self, level: "SupportLevel") -> "SupportLevel":
        self._next = level
        return level

    def handle_ticket(self, ticket: dict) -> str:
        if ticket["priority"] <= self._max_priority:
            return f"  {self._name} resolved: {ticket['issue']}"
        if self._next:
            print(f"  {self._name} escalating → {self._next._name}")
            return self._next.handle_ticket(ticket)
        return f"  No one could handle: {ticket['issue']}"


class Level1Support(SupportLevel):
    def __init__(self):
        super().__init__("L1 Support", max_priority=2)


class Level2Support(SupportLevel):
    def __init__(self):
        super().__init__("L2 Support", max_priority=4)


class Level3Support(SupportLevel):
    def __init__(self):
        super().__init__("L3 Engineering", max_priority=5)


"""
=============================================================================
5. WHEN TO USE
=============================================================================

USE when:
  ✅ Multiple objects may handle a request
  ✅ Handler set should be configurable/dynamic
  ✅ You want to decouple senders from receivers
  ✅ Pipeline/middleware processing

DON'T USE when:
  ❌ Only one handler can process the request (just call it directly)
  ❌ The handling order doesn't matter


=============================================================================
KEY TAKEAWAYS
=============================================================================

1. Chain lets multiple handlers try to process a request
2. Handlers are chained — request passes until one handles it
3. Classic: linked list of Handler objects
4. Pythonic: list of functions (pipeline)
5. Middleware in web frameworks IS this pattern
6. Common: request filtering, validation, support escalation, logging
"""

if __name__ == "__main__":
    print("=== Classic Chain ===")
    spam = SpamFilter()
    auth = AuthFilter()
    rate = RateLimitFilter(max_requests=2)
    final = RequestHandler()
    spam.set_next(auth).set_next(rate).set_next(final)

    requests = [
        {"body": "Buy spam now!", "authenticated": True},
        {"body": "Hello world", "authenticated": False},
        {"body": "Request 1", "authenticated": True},
        {"body": "Request 2", "authenticated": True},
        {"body": "Request 3", "authenticated": True},
    ]
    for req in requests:
        print(f"  {spam.handle(req)}")

    print("\n=== Pythonic Pipeline ===")
    pipe = Pipeline()
    pipe.add(spam_check).add(auth_check).add(size_check)
    print(f"  {pipe.process({'body': 'spam here', 'authenticated': True})}")
    print(f"  {pipe.process({'body': 'hello', 'authenticated': False})}")
    print(f"  {pipe.process({'body': 'valid message', 'authenticated': True})}")

    print("\n=== Support Escalation ===")
    l1 = Level1Support()
    l2 = Level2Support()
    l3 = Level3Support()
    l1.set_next(l2).set_next(l3)

    tickets = [
        {"issue": "Password reset", "priority": 1},
        {"issue": "Data migration", "priority": 3},
        {"issue": "System outage", "priority": 5},
    ]
    for t in tickets:
        print(l1.handle_ticket(t))


# =============================================================================
# FURTHER READING
# =============================================================================
# - Refactoring.Guru -- Chain of Responsibility: pass a request along a
#   chain until a handler processes it
#   https://refactoring.guru/design-patterns/chain-of-responsibility
# - SourceMaking -- Chain of Responsibility: handler decoupling
#   https://sourcemaking.com/design_patterns/chain_of_responsibility
# - GoF, "Design Patterns" -- Chain of Responsibility chapter
#   (no stable URL)
# =============================================================================
