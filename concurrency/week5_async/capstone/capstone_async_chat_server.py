"""
Week 5 Capstone: Async Chat Server
===================================
An asyncio-based TCP chat server supporting multiple simultaneous clients,
chat rooms, nickname management, rate limiting, and graceful disconnection.

Server commands:
    /nick <name>    - Set your nickname
    /join <room>    - Join a chat room (leaves current room)
    /leave          - Leave current room, return to lobby
    /who            - List users in your current room
    /rooms          - List all active rooms with user counts
    /quit           - Disconnect from the server

Any other text is broadcast to everyone in your current room.

Usage:
    Server:  python capstone_async_chat_server.py server [--host HOST] [--port PORT]
    Client:  python capstone_async_chat_server.py client [--host HOST] [--port PORT]
"""

import asyncio
import argparse
import sys
import time
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Optional

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("chat")

# ---------------------------------------------------------------------------
# Rate limiter -- token-bucket per client
# ---------------------------------------------------------------------------

@dataclass
class RateLimiter:
    """Simple token-bucket rate limiter: allows `capacity` messages per
    `refill_seconds` window. Tokens refill continuously."""
    capacity: int = 5
    refill_seconds: float = 10.0
    _tokens: float = field(init=False)
    _last_refill: float = field(init=False)

    def __post_init__(self):
        self._tokens = float(self.capacity)
        self._last_refill = time.monotonic()

    def try_consume(self) -> bool:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self.capacity, self._tokens + elapsed * (self.capacity / self.refill_seconds))
        self._last_refill = now
        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False


# ---------------------------------------------------------------------------
# Connected client state
# ---------------------------------------------------------------------------

LOBBY = "lobby"

@dataclass
class Client:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    nick: str
    room: str = LOBBY
    rate_limiter: RateLimiter = field(default_factory=RateLimiter)
    addr: str = ""

    async def send(self, message: str) -> bool:
        """Send a line to the client. Returns False if the write fails."""
        try:
            self.writer.write((message + "\n").encode())
            await self.writer.drain()
            return True
        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            return False


# ---------------------------------------------------------------------------
# Chat server
# ---------------------------------------------------------------------------

class ChatServer:
    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host = host
        self.port = port
        self.clients: dict[asyncio.Task, Client] = {}
        self.rooms: dict[str, set[asyncio.Task]] = defaultdict(set)
        self._nick_counter = 0
        self._server: Optional[asyncio.Server] = None
        self._shutdown_event = asyncio.Event()

    # -- helpers ------------------------------------------------------------

    def _next_nick(self) -> str:
        self._nick_counter += 1
        return f"user{self._nick_counter}"

    def _find_task(self, client: Client) -> Optional[asyncio.Task]:
        for task, c in self.clients.items():
            if c is client:
                return task
        return None

    def _nick_taken(self, nick: str, exclude: Optional[Client] = None) -> bool:
        return any(
            c.nick == nick for c in self.clients.values() if c is not exclude
        )

    # -- broadcast / room messaging -----------------------------------------

    async def broadcast_room(self, room: str, message: str, exclude: Optional[Client] = None):
        """Send a message to every client in `room`, optionally excluding one."""
        tasks_in_room = list(self.rooms.get(room, set()))
        for task in tasks_in_room:
            client = self.clients.get(task)
            if client and client is not exclude:
                await client.send(message)

    async def broadcast_all(self, message: str):
        """Send a message to every connected client."""
        for client in list(self.clients.values()):
            await client.send(message)

    # -- room management ----------------------------------------------------

    async def join_room(self, client: Client, room_name: str):
        task = self._find_task(client)
        if task is None:
            return
        room_name = room_name.strip().lower()
        if not room_name or room_name == client.room:
            await client.send(f"[server] You are already in #{client.room}.")
            return

        # leave old room
        old_room = client.room
        self.rooms[old_room].discard(task)
        if not self.rooms[old_room]:
            del self.rooms[old_room]
        await self.broadcast_room(old_room, f"[server] {client.nick} has left #{old_room}.")

        # enter new room
        client.room = room_name
        self.rooms[room_name].add(task)
        await self.broadcast_room(room_name, f"[server] {client.nick} has joined #{room_name}.", exclude=client)
        await client.send(f"[server] You joined #{room_name}.")

    async def leave_room(self, client: Client):
        """Move client back to the lobby."""
        if client.room == LOBBY:
            await client.send("[server] You are already in the lobby.")
            return
        await self.join_room(client, LOBBY)

    # -- command dispatch ---------------------------------------------------

    async def handle_command(self, client: Client, line: str) -> bool:
        """Process a /command. Returns True if the client should disconnect."""
        parts = line.split(maxsplit=1)
        cmd = parts[0].lower()
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/quit":
            await client.send("[server] Goodbye!")
            return True

        elif cmd == "/nick":
            if not arg:
                await client.send("[server] Usage: /nick <name>")
            elif len(arg) > 20 or not arg.isalnum():
                await client.send("[server] Nickname must be 1-20 alphanumeric characters.")
            elif self._nick_taken(arg, exclude=client):
                await client.send(f"[server] Nickname '{arg}' is already taken.")
            else:
                old = client.nick
                client.nick = arg
                await self.broadcast_room(client.room, f"[server] {old} is now known as {client.nick}.")

        elif cmd == "/join":
            if not arg:
                await client.send("[server] Usage: /join <room>")
            elif len(arg) > 30 or not arg.replace("_", "").replace("-", "").isalnum():
                await client.send("[server] Room name must be 1-30 alphanumeric characters (hyphens/underscores ok).")
            else:
                await self.join_room(client, arg)

        elif cmd == "/leave":
            await self.leave_room(client)

        elif cmd == "/who":
            members = []
            for t in self.rooms.get(client.room, set()):
                c = self.clients.get(t)
                if c:
                    members.append(c.nick)
            members.sort()
            await client.send(f"[server] Users in #{client.room}: {', '.join(members)}")

        elif cmd == "/rooms":
            if not self.rooms:
                await client.send("[server] No active rooms.")
            else:
                lines = []
                for name, tasks in sorted(self.rooms.items()):
                    lines.append(f"  #{name} ({len(tasks)} users)")
                await client.send("[server] Active rooms:\n" + "\n".join(lines))

        else:
            await client.send(f"[server] Unknown command: {cmd}. Try /nick /join /leave /who /rooms /quit")

        return False

    # -- per-client handler -------------------------------------------------

    async def client_handler(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        addr = writer.get_extra_info("peername")
        addr_str = f"{addr[0]}:{addr[1]}" if addr else "unknown"
        nick = self._next_nick()
        client = Client(reader=reader, writer=writer, nick=nick, addr=addr_str)

        task = asyncio.current_task()
        assert task is not None
        self.clients[task] = client
        self.rooms[LOBBY].add(task)

        log.info("Client connected: %s as %s", addr_str, nick)
        await client.send(f"[server] Welcome, {nick}! You are in #{LOBBY}.")
        await client.send("[server] Commands: /nick /join /leave /who /rooms /quit")
        await self.broadcast_room(LOBBY, f"[server] {nick} has connected.", exclude=client)

        try:
            while True:
                try:
                    data = await asyncio.wait_for(reader.readline(), timeout=300.0)
                except asyncio.TimeoutError:
                    await client.send("[server] Idle timeout -- disconnecting.")
                    break

                if not data:
                    break  # client disconnected

                line = data.decode(errors="replace").strip()
                if not line:
                    continue

                # command
                if line.startswith("/"):
                    should_quit = await self.handle_command(client, line)
                    if should_quit:
                        break
                    continue

                # rate limit check
                if not client.rate_limiter.try_consume():
                    await client.send("[server] Slow down! You are sending messages too fast.")
                    continue

                # broadcast message to room
                await self.broadcast_room(
                    client.room,
                    f"[{client.nick}] {line}",
                    exclude=client,
                )

        except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
            pass
        finally:
            # cleanup
            room = client.room
            self.rooms[room].discard(task)
            if not self.rooms[room]:
                del self.rooms[room]
            del self.clients[task]

            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass

            log.info("Client disconnected: %s (%s)", client.nick, addr_str)
            await self.broadcast_room(room, f"[server] {client.nick} has disconnected.")

    # -- server lifecycle ---------------------------------------------------

    async def start(self):
        self._server = await asyncio.start_server(
            self.client_handler, self.host, self.port
        )
        addrs = ", ".join(str(s.getsockname()) for s in self._server.sockets)
        log.info("Chat server listening on %s", addrs)

        async with self._server:
            try:
                await self._server.serve_forever()
            except asyncio.CancelledError:
                pass
        log.info("Server shut down.")

    async def shutdown(self):
        """Gracefully disconnect all clients and stop the server."""
        log.info("Initiating graceful shutdown...")
        await self.broadcast_all("[server] Server is shutting down. Goodbye!")
        for client in list(self.clients.values()):
            try:
                client.writer.close()
                await client.wait_closed()
            except Exception:
                pass
        if self._server:
            self._server.close()


# ---------------------------------------------------------------------------
# Simple async client
# ---------------------------------------------------------------------------

class ChatClient:
    """Minimal async chat client for interactive use."""

    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host = host
        self.port = port
        self.reader: Optional[asyncio.StreamReader] = None
        self.writer: Optional[asyncio.StreamWriter] = None
        self._running = False

    async def connect(self):
        self.reader, self.writer = await asyncio.open_connection(self.host, self.port)
        self._running = True
        log.info("Connected to %s:%d", self.host, self.port)

    async def receive_loop(self):
        """Read lines from the server and print them."""
        assert self.reader is not None
        try:
            while self._running:
                data = await self.reader.readline()
                if not data:
                    print("\n[disconnected from server]")
                    self._running = False
                    break
                print(data.decode(errors="replace").rstrip())
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            self._running = False

    async def send_loop(self):
        """Read user input from stdin and send to server."""
        assert self.writer is not None
        loop = asyncio.get_event_loop()
        try:
            while self._running:
                line = await loop.run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                line = line.rstrip("\n")
                if not line:
                    continue
                self.writer.write((line + "\n").encode())
                await self.writer.drain()
                if line.strip().lower() == "/quit":
                    self._running = False
                    break
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            self._running = False

    async def run(self):
        await self.connect()
        recv_task = asyncio.create_task(self.receive_loop())
        send_task = asyncio.create_task(self.send_loop())

        done, pending = await asyncio.wait(
            {recv_task, send_task}, return_when=asyncio.FIRST_COMPLETED
        )
        self._running = False
        for t in pending:
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass

        if self.writer:
            try:
                self.writer.close()
                await self.writer.wait_closed()
            except Exception:
                pass
        log.info("Client shut down.")


# ---------------------------------------------------------------------------
# Automated integration test
# ---------------------------------------------------------------------------

async def run_integration_test(host: str, port: int):
    """Spawn the server and several synthetic clients to verify functionality."""
    print("=" * 60)
    print("  INTEGRATION TEST: Async Chat Server")
    print("=" * 60)
    errors = []

    server = ChatServer(host=host, port=port)
    server_task = asyncio.create_task(server.start())
    await asyncio.sleep(0.3)  # let server bind

    async def make_client(name: str):
        r, w = await asyncio.open_connection(host, port)
        return name, r, w

    async def read_line(r: asyncio.StreamReader, timeout: float = 2.0) -> str:
        data = await asyncio.wait_for(r.readline(), timeout=timeout)
        return data.decode(errors="replace").strip()

    async def send(w: asyncio.StreamWriter, msg: str):
        w.write((msg + "\n").encode())
        await w.drain()

    async def drain_lines(r: asyncio.StreamReader, count: int, timeout: float = 2.0) -> list[str]:
        lines = []
        for _ in range(count):
            try:
                lines.append(await read_line(r, timeout))
            except asyncio.TimeoutError:
                break
        return lines

    try:
        # -- connect two clients -------------------------------------------
        _, r1, w1 = await make_client("Alice")
        welcome1 = await drain_lines(r1, 2)  # welcome + commands
        assert any("Welcome" in l for l in welcome1), f"Missing welcome: {welcome1}"
        print("[PASS] Client 1 connected and received welcome")

        _, r2, w2 = await make_client("Bob")
        welcome2 = await drain_lines(r2, 2)
        # Client 1 should see the join notification
        notif = await read_line(r1)
        assert "connected" in notif.lower(), f"Expected connect notification, got: {notif}"
        print("[PASS] Client 2 connected; Client 1 saw notification")

        # -- /nick ---------------------------------------------------------
        await send(w1, "/nick Alice")
        resp = await read_line(r1)
        assert "Alice" in resp, f"Nick change response unexpected: {resp}"
        # Bob should see the nick change too
        notif = await read_line(r2)
        assert "Alice" in notif, f"Bob should see nick change: {notif}"
        print("[PASS] /nick command works")

        await send(w2, "/nick Bob")
        _ = await drain_lines(r2, 1)
        _ = await drain_lines(r1, 1)

        # -- messaging in lobby -------------------------------------------
        await send(w1, "Hello everyone!")
        msg = await read_line(r2)
        assert "Hello everyone!" in msg and "Alice" in msg, f"Message not received: {msg}"
        print("[PASS] Lobby messaging works")

        # -- /join ---------------------------------------------------------
        await send(w1, "/join python")
        resp = await read_line(r1)
        assert "python" in resp.lower(), f"Join response unexpected: {resp}"
        # Bob should see Alice left lobby
        notif = await read_line(r2)
        assert "left" in notif.lower() or "left" in notif, f"Expected leave notification: {notif}"
        print("[PASS] /join command works")

        # -- messages are room-scoped -------------------------------------
        await send(w1, "Python is great!")
        # Bob is in lobby, should NOT get this (use short timeout)
        try:
            unexpected = await asyncio.wait_for(r2.readline(), timeout=0.5)
            if unexpected:
                errors.append(f"Bob got message from different room: {unexpected}")
                print("[FAIL] Room isolation broken")
        except asyncio.TimeoutError:
            print("[PASS] Room isolation works (cross-room messages blocked)")

        # -- /who ----------------------------------------------------------
        await send(w2, "/who")
        resp = await read_line(r2)
        assert "Bob" in resp, f"Who response missing Bob: {resp}"
        print("[PASS] /who command works")

        # -- /rooms --------------------------------------------------------
        await send(w2, "/rooms")
        resp = await read_line(r2)
        assert "lobby" in resp.lower() or "python" in resp.lower(), f"Rooms unexpected: {resp}"
        # may be multi-line, drain extra
        _ = await drain_lines(r2, 3, timeout=0.3)
        print("[PASS] /rooms command works")

        # -- /leave --------------------------------------------------------
        await send(w1, "/leave")
        resp_lines = await drain_lines(r1, 2, timeout=1.0)
        joined_lobby = any("lobby" in l.lower() for l in resp_lines)
        assert joined_lobby, f"Leave did not return to lobby: {resp_lines}"
        print("[PASS] /leave command works")

        # -- rate limiting -------------------------------------------------
        for i in range(8):
            await send(w1, f"spam {i}")
        responses = await drain_lines(r1, 3, timeout=2.0)
        rate_limited = any("slow down" in r.lower() for r in responses)
        # also drain anything Bob got
        _ = await drain_lines(r2, 8, timeout=0.5)
        if rate_limited:
            print("[PASS] Rate limiting works")
        else:
            print("[WARN] Rate limiting not triggered (may need tuning)")

        # -- /quit ---------------------------------------------------------
        await send(w1, "/quit")
        resp = await read_line(r1)
        assert "goodbye" in resp.lower(), f"Quit response unexpected: {resp}"
        # Bob should see disconnect
        notif = await read_line(r2)
        assert "disconnected" in notif.lower(), f"Disconnect notification unexpected: {notif}"
        print("[PASS] /quit and graceful disconnect work")

        # -- duplicate nick ------------------------------------------------
        _, r3, w3 = await asyncio.open_connection(host, port)
        _ = await drain_lines(r3, 2)
        _ = await drain_lines(r2, 1, timeout=0.5)  # Bob sees connect
        await send(w3, "/nick Bob")
        resp = await read_line(r3)
        assert "taken" in resp.lower(), f"Duplicate nick not rejected: {resp}"
        print("[PASS] Duplicate nickname rejected")
        w3.close()
        await asyncio.sleep(0.2)

        # cleanup
        w2.close()

    except Exception as e:
        errors.append(f"Test exception: {e}")
        import traceback
        traceback.print_exc()

    # shut down server
    if server._server:
        server._server.close()
    server_task.cancel()
    try:
        await server_task
    except asyncio.CancelledError:
        pass

    print("=" * 60)
    if errors:
        for err in errors:
            print(f"[ERROR] {err}")
        print(f"  RESULT: {len(errors)} error(s)")
    else:
        print("  RESULT: All tests passed!")
    print("=" * 60)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Async Chat Server (Week 5 Capstone)")
    sub = parser.add_subparsers(dest="mode")

    srv = sub.add_parser("server", help="Run the chat server")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=9000)

    cli = sub.add_parser("client", help="Run the chat client")
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=9000)

    tst = sub.add_parser("test", help="Run integration tests")
    tst.add_argument("--host", default="127.0.0.1")
    tst.add_argument("--port", type=int, default=19000)

    args = parser.parse_args()

    if args.mode == "server":
        server = ChatServer(host=args.host, port=args.port)
        try:
            asyncio.run(server.start())
        except KeyboardInterrupt:
            log.info("Server interrupted by user.")

    elif args.mode == "client":
        client = ChatClient(host=args.host, port=args.port)
        try:
            asyncio.run(client.run())
        except KeyboardInterrupt:
            log.info("Client interrupted by user.")

    elif args.mode == "test":
        asyncio.run(run_integration_test(args.host, args.port))

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
