"""
Module 4.6: Chain of Responsibility Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does Chain of Responsibility do?
# A) Creates a chain of objects
# B) Passes a request along a chain of handlers until one handles it
# C) Links databases together
# D) Creates a linked list

# Q2: Can multiple handlers in the chain process the same request?
# A) No, only one
# B) Yes, if designed as a pipeline (each handler processes and passes along)
# C) Only in Python
# D) Never

# Q3: How is the chain terminated?
# A) It always reaches the end
# B) A handler either handles the request (stopping) or passes to the next
# C) By a timer
# D) By the user

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Chain of Responsibility passes requests along handlers
# Q2: B — Pipeline variant allows multiple handlers to process
# Q3: B — A handler decides to handle or pass


# ============================================================================
# EXERCISE 1: HTTP Middleware Pipeline
# ============================================================================
# Task: Build a middleware pipeline for HTTP requests:
#   - AuthMiddleware: checks for auth token
#   - LoggingMiddleware: logs the request
#   - RateLimitMiddleware: checks rate limits
#   - RequestHandler: final handler
#   - Each middleware can pass to next or reject

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HttpRequest:
    path: str
    method: str = "GET"
    headers: dict = field(default_factory=dict)
    body: Any = None


@dataclass
class HttpResponse:
    status: int
    body: str


class Middleware(ABC):
    def __init__(self):
        self._next = None

    def set_next(self, middleware):
        self._next = middleware
        return middleware

    @abstractmethod
    def handle(self, request: HttpRequest) -> HttpResponse:
        pass

    def pass_to_next(self, request: HttpRequest) -> HttpResponse:
        if self._next:
            return self._next.handle(request)
        return HttpResponse(404, "No handler found")


class LoggingMiddleware(Middleware):
    def handle(self, request: HttpRequest) -> HttpResponse:
        print(f"[LOG] {request.method} {request.path}")
        response = self.pass_to_next(request)
        print(f"[LOG] Response: {response.status}")
        return response


class AuthMiddleware(Middleware):
    def handle(self, request: HttpRequest) -> HttpResponse:
        token = request.headers.get("Authorization")
        if not token:
            return HttpResponse(401, "Unauthorized: No token provided")
        if not token.startswith("Bearer "):
            return HttpResponse(401, "Unauthorized: Invalid token format")
        print(f"[AUTH] Authenticated with token")
        return self.pass_to_next(request)


class RateLimitMiddleware(Middleware):
    def __init__(self, max_requests=5):
        super().__init__()
        self._request_count = 0
        self._max = max_requests

    def handle(self, request: HttpRequest) -> HttpResponse:
        self._request_count += 1
        if self._request_count > self._max:
            return HttpResponse(429, "Too Many Requests")
        print(f"[RATE] Request {self._request_count}/{self._max}")
        return self.pass_to_next(request)


class RequestHandler(Middleware):
    def handle(self, request: HttpRequest) -> HttpResponse:
        return HttpResponse(200, f"Handled {request.method} {request.path}")


def build_pipeline(*middlewares):
    for i in range(len(middlewares) - 1):
        middlewares[i].set_next(middlewares[i + 1])
    return middlewares[0]


# ============================================================================
# EXERCISE 2: Support Ticket Escalation
# ============================================================================
# Task: Build a support ticket system:
#   - Level1Support: handles basic issues (password reset, FAQ)
#   - Level2Support: handles technical issues
#   - Level3Support: handles critical/security issues
#   - Manager: handles everything else

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

@dataclass
class SupportTicket:
    title: str
    severity: str
    description: str


class SupportHandler(ABC):
    def __init__(self):
        self._next = None

    def set_next(self, handler):
        self._next = handler
        return handler

    @abstractmethod
    def handle(self, ticket: SupportTicket) -> str:
        pass

    def escalate(self, ticket: SupportTicket) -> str:
        if self._next:
            return self._next.handle(ticket)
        return f"No one can handle ticket: {ticket.title}"


class Level1Support(SupportHandler):
    _can_handle = {"password_reset", "faq", "billing"}

    def handle(self, ticket: SupportTicket) -> str:
        if ticket.severity == "low" or ticket.title.lower() in self._can_handle:
            return f"[L1] Resolved: {ticket.title}"
        return self.escalate(ticket)


class Level2Support(SupportHandler):
    def handle(self, ticket: SupportTicket) -> str:
        if ticket.severity in ("low", "medium"):
            return f"[L2] Resolved: {ticket.title}"
        return self.escalate(ticket)


class Level3Support(SupportHandler):
    def handle(self, ticket: SupportTicket) -> str:
        if ticket.severity in ("high", "critical"):
            return f"[L3] Resolved: {ticket.title}"
        return self.escalate(ticket)


class ManagerSupport(SupportHandler):
    def handle(self, ticket: SupportTicket) -> str:
        return f"[Manager] Escalated and resolved: {ticket.title}"


def _verify():
    # Chain/pipeline: each middleware handles or passes to the next
    pipeline = build_pipeline(
        LoggingMiddleware(),
        AuthMiddleware(),
        RateLimitMiddleware(max_requests=3),
        RequestHandler(),
    )
    auth = {"Authorization": "Bearer t"}
    assert pipeline.handle(HttpRequest("/a", headers=auth)).status == 200   # count 1
    assert pipeline.handle(HttpRequest("/b", headers=auth)).status == 200   # count 2
    # missing token rejected at auth -> never reaches rate limiter
    assert pipeline.handle(HttpRequest("/c", headers={})).status == 401
    assert pipeline.handle(HttpRequest("/d", headers=auth)).status == 200   # count 3 (<= max)
    assert pipeline.handle(HttpRequest("/e", headers=auth)).status == 429   # count 4 (> max)
    # malformed token also rejected at auth
    assert pipeline.handle(HttpRequest("/f", headers={"Authorization": "tok"})).status == 401

    # Support escalation routes each ticket to the right handler level
    def fresh_chain():
        l1 = Level1Support()
        l1.set_next(Level2Support()).set_next(Level3Support()).set_next(ManagerSupport())
        return l1

    assert fresh_chain().handle(SupportTicket("password_reset", "low", "")).startswith("[L1]")
    assert fresh_chain().handle(SupportTicket("slow_query", "medium", "")).startswith("[L2]")
    assert fresh_chain().handle(SupportTicket("breach", "critical", "")).startswith("[L3]")
    assert fresh_chain().handle(SupportTicket("alien", "unknown", "")).startswith("[Manager]")
    # L1 also handles known titles regardless of severity
    assert fresh_chain().handle(SupportTicket("faq", "high", "")).startswith("[L1]")


if __name__ == "__main__":
    print("=== Exercise 1: HTTP Middleware ===")
    pipeline = build_pipeline(
        LoggingMiddleware(),
        AuthMiddleware(),
        RateLimitMiddleware(max_requests=3),
        RequestHandler(),
    )

    requests = [
        HttpRequest("/api/users", headers={"Authorization": "Bearer abc123"}),
        HttpRequest("/api/products", headers={"Authorization": "Bearer abc123"}),
        HttpRequest("/api/data", headers={}),
        HttpRequest("/api/items", headers={"Authorization": "Bearer abc123"}),
    ]

    for req in requests:
        print(f"\n--- {req.method} {req.path} ---")
        resp = pipeline.handle(req)
        print(f"=> {resp.status}: {resp.body}")

    print("\n=== Exercise 2: Support Escalation ===")
    chain = Level1Support()
    chain.set_next(Level2Support()).set_next(Level3Support()).set_next(ManagerSupport())

    tickets = [
        SupportTicket("password_reset", "low", "Can't log in"),
        SupportTicket("slow_query", "medium", "Database is slow"),
        SupportTicket("data_breach", "critical", "Unauthorized access detected"),
        SupportTicket("alien_invasion", "unknown", "Help!"),
    ]

    for ticket in tickets:
        result = chain.handle(ticket)
        print(f"  {ticket.title} ({ticket.severity}): {result}")

    _verify()
    print("[OK] exercise_day_29.py verification passed")
