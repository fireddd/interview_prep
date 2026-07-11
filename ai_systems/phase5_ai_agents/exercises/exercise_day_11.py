"""
Exercise — Day 11: MCP (Model Context Protocol)

Python 3 stdlib only. Deterministic. Runs to exit 0.

-----------------------------------------------------------------------------
PROBLEM
-----------------------------------------------------------------------------
MCP decouples tool providers from agents: write a SERVER once, any host can use
it. A host connects to many servers, and two servers may each expose a tool
called `search`. Build a Registry that lets servers register named tools and
exposes them NAMESPACED as `server.tool`, so `github.search` and `wiki.search`
coexist and are both callable through the registry.

=============================================================================
QUIZ (answer before you code)
=============================================================================
Q1. What problem does MCP solve, in one line?
Q2. What three things can an MCP server expose, and how are tools discovered?
Q3. Tool vs resource — who initiates each?
Q4. Transport and auth for local vs remote MCP servers?
Q5. Why namespace discovered tools by server?

--- ANSWERS ---
A1. It DECOUPLES tool providers from agents — the N-agents x M-tools matrix
    collapses to N + M. "USB-C for AI tools": write a server once, any MCP host
    can use it with no agent-side code.
A2. TOOLS (callable functions, discovered at runtime via list_tools), RESOURCES
    (readable context by URI, host-controlled), and PROMPTS (templates).
A3. A tool is the MODEL deciding to call a function; a resource is the HOST
    pulling in readable context (a file/row/doc) by URI.
A4. stdio for local servers (spawned process over stdin/stdout); Streamable HTTP
    for remote. Remote servers authenticate via OAuth so the agent holds no
    secrets.
A5. So two servers can each expose a `search` tool without colliding — the agent
    sees `github.search` vs `wiki.search`.

=============================================================================
YOUR TASK (fill in the stub)
=============================================================================
Implement the Registry class:
  - register_server(name, tools): `tools` maps tool_name -> callable(input)->str.
    Registering the same server name twice is an error (raise ValueError).
  - list_tools(): return a SORTED list of fully-qualified names "server.tool".
  - call(qualified_name, input): look up "server.tool", run it, return the str.
    Unknown qualified name -> KeyError.
Two servers each exposing `search` must NOT collide, and both must be callable.
"""

from __future__ import annotations

from typing import Callable, Dict, List


class Registry:
    def __init__(self) -> None:
        # TODO(you): store servers -> {tool_name: callable}
        raise NotImplementedError

    def register_server(self, name: str,
                        tools: Dict[str, Callable[[dict], str]]) -> None:
        # TODO(you): reject duplicate server names
        raise NotImplementedError

    def list_tools(self) -> List[str]:
        # TODO(you): return sorted "server.tool" names
        raise NotImplementedError

    def call(self, qualified_name: str, inp: dict) -> str:
        # TODO(you): split on the first '.', look up, run
        raise NotImplementedError


# =============================================================================
# REFERENCE SOLUTION (don't peek until done)
# =============================================================================

class _RefRegistry:
    def __init__(self) -> None:
        self._servers: Dict[str, Dict[str, Callable[[dict], str]]] = {}

    def register_server(self, name, tools):
        if name in self._servers:
            raise ValueError(f"server already registered: {name}")
        self._servers[name] = dict(tools)

    def list_tools(self):
        names = []
        for server, tools in self._servers.items():
            for tool in tools:
                names.append(f"{server}.{tool}")
        return sorted(names)

    def call(self, qualified_name, inp):
        server, _, tool = qualified_name.partition(".")
        if server not in self._servers or tool not in self._servers[server]:
            raise KeyError(f"no such tool: {qualified_name}")
        return self._servers[server][tool](inp)


# =============================================================================
# TESTS
# =============================================================================

def tests() -> None:
    reg = _RefRegistry()
    reg.register_server("github", {
        "search": lambda inp: f"github results for {inp['q']}",
        "create_issue": lambda inp: f"issue #{inp['n']}",
    })
    reg.register_server("wiki", {
        "search": lambda inp: f"wiki page for {inp['q']}",
    })

    tools = reg.list_tools()
    # both `search` tools exist, namespaced, no collision
    assert "github.search" in tools
    assert "wiki.search" in tools
    assert tools == sorted(tools)                       # deterministic order
    assert len(tools) == 3                              # 2 + 1, none lost

    # both callable, dispatched to the right server
    assert reg.call("github.search", {"q": "mcp"}) == "github results for mcp"
    assert reg.call("wiki.search", {"q": "mcp"}) == "wiki page for mcp"
    assert reg.call("github.create_issue", {"n": 7}) == "issue #7"

    # duplicate server registration is rejected
    dup = False
    try:
        reg.register_server("github", {"x": lambda i: "x"})
    except ValueError:
        dup = True
    assert dup is True

    # unknown qualified name raises KeyError
    missing = False
    try:
        reg.call("slack.search", {"q": "z"})
    except KeyError:
        missing = True
    assert missing is True


if __name__ == "__main__":
    tests()
    print("All tests passed.")
