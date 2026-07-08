"""
=============================================================================
Day 11 — MCP: the Model Context Protocol
=============================================================================

Probed at: Anthropic, Glean, and any team wiring an agent to real systems
(GitHub, Slack, a database, internal APIs). "How do you give the agent tools
without hard-coding an integration per tool?" — the answer is MCP.

Day 10 showed the agent loop consuming a fixed list of tools your harness
defines. That doesn't scale: every new capability (Jira, Postgres, a wiki)
means bespoke glue inside the agent. MCP is an OPEN PROTOCOL that standardizes
how an agent connects to external tools, data, and prompts — think "USB-C for
AI tools." Write an MCP SERVER for a capability once; ANY MCP-speaking agent
(Claude Code, an IDE, your own harness) can use it, with no agent-side code.

-----------------------------------------------------------------------------
ARCHITECTURE — client/server, and what a server exposes
-----------------------------------------------------------------------------
    ┌──────────────────────────┐        ┌──────────────────────────┐
    │  HOST (the agent app)     │        │   MCP SERVER (a capability)│
    │  ┌────────────────────┐   │  MCP   │   exposes:                 │
    │  │  MCP CLIENT         │◄──┼───────►│    • tools     (functions) │
    │  │  (one per server)   │   │  JSON- │    • resources (read data) │
    │  └────────────────────┘   │  RPC   │    • prompts   (templates) │
    │  agent loop (Day 10)      │        └──────────────────────────┘
    └──────────────────────────┘         e.g. a GitHub server, a
     one host, many clients →              Postgres server, a filesystem
     many servers                          server

Three things a server can expose:
  - TOOLS: callable functions the model may invoke (the Day-10 primitive), now
    DISCOVERED at runtime via `list_tools` instead of hard-coded.
  - RESOURCES: readable context the host can pull in (a file, a row, a doc) —
    addressed by URI, application-controlled (not the model calling a function).
  - PROMPTS: reusable prompt/message templates the server offers the user.

TRANSPORT: stdio (spawn a local server process, talk over stdin/stdout) for
local tools; Streamable HTTP for remote servers. Remote servers authenticate
with OAuth — the agent never hard-codes the server's secrets.

WHY IT MATTERS (the interview point): MCP DECOUPLES tool providers from agents.
The N agents × M tools integration matrix collapses to N + M — each side
implements the protocol once. Discovery is dynamic, so tools can be added
without shipping a new agent build.

This file is a clearly-labeled IN-PROCESS SIMULATION: the "servers" are Python
objects and the "protocol" is direct method calls (no sockets/JSON-RPC), so the
DISCOVER → ADAPT → CALL flow — the part you reason about — is what runs.
=============================================================================
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


# --- The protocol surface an MCP server implements --------------------------

@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class MCPResource:
    uri: str                 # e.g. "file:///docs/policy.md" or "db://users/42"
    text: str


class MCPServer:
    """A capability exposed over MCP. Real servers speak JSON-RPC over stdio or
    Streamable HTTP; here the 'wire' is direct method calls."""

    def __init__(self, name: str):
        self.name = name
        self._tools: dict[str, tuple[MCPToolSpec, Callable[[dict], str]]] = {}
        self._resources: dict[str, MCPResource] = {}

    # --- server-author API ---
    def add_tool(self, spec: MCPToolSpec, impl: Callable[[dict], str]) -> None:
        self._tools[spec.name] = (spec, impl)

    def add_resource(self, res: MCPResource) -> None:
        self._resources[res.uri] = res

    # --- protocol methods the client calls ---
    def list_tools(self) -> list[MCPToolSpec]:
        return [spec for spec, _ in self._tools.values()]

    def call_tool(self, name: str, arguments: dict) -> str:
        if name not in self._tools:
            raise KeyError(f"{self.name}: no tool {name!r}")
        return self._tools[name][1](arguments)

    def list_resources(self) -> list[str]:
        return list(self._resources)

    def read_resource(self, uri: str) -> str:
        return self._resources[uri].text


# --- The host: one client per server, namespaced tool discovery -------------

class MCPHost:
    """The agent side. Connects to servers, DISCOVERS their tools, and adapts
    them into the flat tool list the Day-10 agent loop consumes."""

    def __init__(self):
        self._servers: dict[str, MCPServer] = {}

    def connect(self, server: MCPServer) -> None:
        self._servers[server.name] = server

    def discover_tools(self) -> dict[str, tuple[str, MCPToolSpec]]:
        """Return {qualified_name: (server_name, spec)} across all servers.

        Tools are namespaced by server so two servers can both expose a `search`
        tool without colliding — the agent sees `github.search`, `wiki.search`.
        """
        catalog: dict[str, tuple[str, MCPToolSpec]] = {}
        for sname, server in self._servers.items():
            for spec in server.list_tools():
                catalog[f"{sname}.{spec.name}"] = (sname, spec)
        return catalog

    def call(self, qualified_name: str, arguments: dict) -> str:
        sname, tool = qualified_name.split(".", 1)
        return self._servers[sname].call_tool(tool, arguments)


# --- Bridge: turn discovered MCP tools into the agent's tool list -----------

def mcp_tools_as_agent_tools(host: MCPHost) -> list[dict]:
    """Adapt MCP tool specs into the {name, description, input_schema} shape the
    Day-10 loop expects. This is the ONLY glue the agent needs — no per-tool code."""
    tools = []
    for qname, (_sname, spec) in host.discover_tools().items():
        tools.append({"name": qname, "description": spec.description,
                      "input_schema": spec.input_schema})
    return tools


# --- Demos ------------------------------------------------------------------

def _build_github_server() -> MCPServer:
    s = MCPServer("github")
    issues = {"repo-a": ["#1 flaky test", "#2 slow query"]}
    s.add_tool(
        MCPToolSpec("list_issues", "List open issues for a repo.",
                    {"type": "object", "properties": {"repo": {"type": "string"}},
                     "required": ["repo"]}),
        lambda a: " | ".join(issues.get(a["repo"], [])) or "no issues",
    )
    s.add_resource(MCPResource("file:///repo-a/README.md", "Repo A: the widget service."))
    return s


def _build_wiki_server() -> MCPServer:
    s = MCPServer("wiki")
    pages = {"oncall": "Escalate P1s to the platform team."}
    s.add_tool(
        MCPToolSpec("search", "Search the internal wiki for a page by keyword.",
                    {"type": "object", "properties": {"q": {"type": "string"}},
                     "required": ["q"]}),
        lambda a: pages.get(a["q"], "no page"),
    )
    return s


def demo_discovery_and_namespacing() -> None:
    print("Demo 1: connect two servers, discover tools, namespaced by server")
    host = MCPHost()
    host.connect(_build_github_server())
    host.connect(_build_wiki_server())
    catalog = host.discover_tools()
    print(f"  discovered: {sorted(catalog)}")
    assert set(catalog) == {"github.list_issues", "wiki.search"}
    # The agent's tool list is derived purely from discovery — zero per-tool glue.
    agent_tools = mcp_tools_as_agent_tools(host)
    assert {t["name"] for t in agent_tools} == {"github.list_issues", "wiki.search"}


def demo_call_across_servers() -> None:
    print("Demo 2: the agent calls tools on different servers by qualified name")
    host = MCPHost()
    host.connect(_build_github_server())
    host.connect(_build_wiki_server())
    out1 = host.call("github.list_issues", {"repo": "repo-a"})
    out2 = host.call("wiki.search", {"q": "oncall"})
    print(f"  github.list_issues -> {out1!r}")
    print(f"  wiki.search        -> {out2!r}")
    assert "flaky test" in out1 and "platform team" in out2


def demo_add_server_no_agent_change() -> None:
    print("Demo 3: adding a capability = connecting a server, NOT editing the agent")
    host = MCPHost()
    host.connect(_build_github_server())
    before = set(host.discover_tools())
    host.connect(_build_wiki_server())              # new capability appears...
    after = set(host.discover_tools())
    print(f"  tools before: {len(before)} -> after connecting wiki: {len(after)}")
    assert after - before == {"wiki.search"}        # ...via discovery, no code change


def demo_resources_are_pulled_not_called() -> None:
    print("Demo 4: RESOURCES are read context (host-controlled), not model tool calls")
    gh = _build_github_server()
    print(f"  resources: {gh.list_resources()}")
    text = gh.read_resource("file:///repo-a/README.md")
    print(f"  read_resource -> {text!r}")
    assert "widget service" in text


def main() -> None:
    demo_discovery_and_namespacing()
    print()
    demo_call_across_servers()
    print()
    demo_add_server_no_agent_change()
    print()
    demo_resources_are_pulled_not_called()
    print("\nAll MCP demos passed (in-process SIMULATION).")


if __name__ == "__main__":
    main()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
# - MCP (Model Context Protocol) is an OPEN, JSON-RPC protocol standardizing how
#   an agent connects to external tools, data, and prompts — "USB-C for AI
#   tools." Write an MCP server once; any MCP host can use it with no agent code.
# - Architecture: a HOST runs one CLIENT per SERVER. A server exposes TOOLS
#   (callable functions), RESOURCES (readable context by URI, host-controlled),
#   and PROMPTS (templates). Tools are DISCOVERED at runtime via list_tools.
# - Transport: stdio for local servers (spawned process), Streamable HTTP for
#   remote ones; remote servers auth via OAuth so the agent holds no secrets.
# - The payoff: MCP DECOUPLES tool providers from agents — the N-agents × M-tools
#   matrix collapses to N + M. New capabilities are added by connecting a server,
#   not by editing the agent (Demo 3).
# - The agent side is thin: discover MCP tool specs, namespace them by server
#   (github.search vs wiki.search), and adapt to the Day-10 {name, description,
#   input_schema} shape. The agent LOOP is unchanged — MCP only supplies tools.
# - RESOURCES ≠ TOOLS: a tool is the model deciding to call a function; a
#   resource is the host pulling in readable context (a file/row/doc) by URI.
# =============================================================================

# =============================================================================
# FURTHER READING
# =============================================================================
# - Model Context Protocol — "Architecture" — hosts/clients/servers, and the
#   tools/resources/prompts primitives —
#   https://modelcontextprotocol.io/docs/concepts/architecture
# - Model Context Protocol — Introduction & full spec (the open standard) —
#   https://modelcontextprotocol.io/introduction
# - Anthropic — "Introducing the Model Context Protocol" (the why + ecosystem) —
#   https://www.anthropic.com/news/model-context-protocol
# =============================================================================
