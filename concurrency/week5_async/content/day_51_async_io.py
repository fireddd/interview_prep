"""Day 51: Async I/O -- Networking and Streams

asyncio is not just about timers and coroutines. Its real power shines when
you do actual I/O -- especially network I/O. The asyncio streams API gives
you a clean, high-level way to build TCP clients and servers without touching
raw sockets or select/poll/epoll directly.

Core API:

    asyncio.open_connection(host, port)
        Returns a (reader, writer) pair. The reader is a StreamReader (for
        reading bytes from the remote end) and the writer is a StreamWriter
        (for sending bytes). This is the client side.

    asyncio.start_server(callback, host, port)
        Starts a TCP server. For every new client connection, the callback
        is invoked with (reader, writer). This is the server side.

    asyncio.StreamReader
        Provides async methods to read data:
            await reader.read(n)        -- read up to n bytes
            await reader.readline()     -- read until b'\\n'
            await reader.readexactly(n) -- read exactly n bytes or raise
            reader.at_eof()             -- True if the remote end closed

    asyncio.StreamWriter
        Provides methods to send data:
            writer.write(data)          -- buffer data (sync, no await)
            await writer.drain()        -- flush the write buffer
            writer.close()              -- initiate close
            await writer.wait_closed()  -- wait until fully closed
            writer.get_extra_info('peername') -- remote address

    Handling multiple clients:
        start_server fires the callback as a new coroutine (task) for each
        client. Each client handler runs concurrently with all others on the
        same event loop -- no threads needed. You can maintain shared state
        (like a set of connected writers) to broadcast messages or track
        who is connected.

Design pattern:
    Server: start_server -> for each client, spawn a handler coroutine
    Client: open_connection -> write requests, read responses
    Shutdown: close the writer, await wait_closed, optionally server.close()

    INTERVIEW: "What is the difference between blocking and non-blocking I/O?" -->
    Blocking I/O suspends the calling thread until the operation completes
    (data arrives or buffer drains).  Non-blocking I/O returns immediately
    with EWOULDBLOCK if no data is ready, so you must poll or use I/O
    multiplexing (select/epoll) to know when to retry.  asyncio combines
    non-blocking sockets with an event loop: the coroutine suspends at
    `await reader.read()`, the loop calls epoll to wait for readiness,
    and resumes the coroutine only when data is available -- giving the
    illusion of blocking code with the efficiency of non-blocking I/O.

    INTERVIEW: "How does asyncio handle 10,000 concurrent connections?" -->
    asyncio uses a single thread with an OS-level I/O multiplexer
    (epoll on Linux, kqueue on macOS).  Each connection is a lightweight
    coroutine, not a thread -- coroutines cost ~1 KB vs ~8 MB per thread
    stack.  The event loop registers all socket FDs with epoll, blocks in
    epoll_wait until any FD is ready, then resumes only the coroutines
    whose I/O completed.  No thread context switches, no lock contention.
"""

import asyncio
import sys


# ---------------------------------------------------------------------------
# Demo 1: Echo server
# ---------------------------------------------------------------------------

async def _echo_handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
) -> None:
    """Handle one echo client: read lines, echo them back."""
    addr = writer.get_extra_info("peername")
    print(f"  [echo-server] Client connected: {addr}")

    while True:
        data = await reader.readline()
        if not data:
            break
        message = data.decode().strip()
        print(f"  [echo-server] Received from {addr}: {message!r}")
        writer.write(f"echo: {message}\n".encode())
        await writer.drain()

    print(f"  [echo-server] Client disconnected: {addr}")
    writer.close()
    await writer.wait_closed()


async def demo_echo_server() -> None:
    """Start an async TCP echo server.

    The server listens on 127.0.0.1:0 (OS-assigned port). For each
    connected client it reads lines and sends them back prefixed with
    'echo: '. This demonstrates asyncio.start_server and the basic
    StreamReader/StreamWriter workflow.

    We run a built-in client against it so the demo is self-contained.
    """
    print("=== demo_echo_server ===\n")

    server = await asyncio.start_server(
        _echo_handle_client, "127.0.0.1", 0,
    )
    addr = server.sockets[0].getsockname()
    host, port = addr[0], addr[1]
    print(f"  [echo-server] Listening on {host}:{port}")

    # Run a quick client against it
    reader, writer = await asyncio.open_connection(host, port)

    for msg in ["Hello", "asyncio is great", "goodbye"]:
        writer.write(f"{msg}\n".encode())
        await writer.drain()
        response = await reader.readline()
        print(f"  [echo-client] Sent {msg!r}, got {response.decode().strip()!r}")

    writer.close()
    await writer.wait_closed()

    # Give the server handler a moment to log the disconnect
    await asyncio.sleep(0.05)

    server.close()
    await server.wait_closed()
    print(f"  [echo-server] Server shut down.\n")


# ---------------------------------------------------------------------------
# Demo 2: Echo client (standalone function)
# ---------------------------------------------------------------------------

async def demo_echo_client() -> None:
    """Connect to a short-lived echo server and exchange messages.

    This demo spins up its own echo server, then demonstrates the pure
    client side: open_connection, send multiple lines, read responses,
    and close cleanly. It shows how simple the client code is compared
    to raw socket programming.
    """
    print("=== demo_echo_client ===\n")

    # Spin up a temporary server for this demo
    server = await asyncio.start_server(
        _echo_handle_client, "127.0.0.1", 0,
    )
    addr = server.sockets[0].getsockname()
    host, port = addr[0], addr[1]
    print(f"  [server] Background echo server on {host}:{port}")

    # --- Client logic ---
    print(f"  [client] Connecting to {host}:{port}...")
    reader, writer = await asyncio.open_connection(host, port)
    print(f"  [client] Connected!")

    messages = [
        "first message",
        "second message",
        "third and final",
    ]

    for msg in messages:
        print(f"  [client] Sending: {msg!r}")
        writer.write(f"{msg}\n".encode())
        await writer.drain()

        reply = await reader.readline()
        print(f"  [client] Reply:   {reply.decode().strip()!r}")

    print(f"  [client] Closing connection...")
    writer.close()
    await writer.wait_closed()
    print(f"  [client] Done.")

    await asyncio.sleep(0.05)
    server.close()
    await server.wait_closed()
    print()


# ---------------------------------------------------------------------------
# Demo 3: Multiple concurrent clients
# ---------------------------------------------------------------------------

async def _run_one_client(
    client_id: int,
    host: str,
    port: int,
    message_count: int,
) -> None:
    """A single client that sends several messages and reads replies."""
    reader, writer = await asyncio.open_connection(host, port)
    for i in range(message_count):
        msg = f"client-{client_id} msg-{i}"
        writer.write(f"{msg}\n".encode())
        await writer.drain()
        reply = await reader.readline()
        print(f"  [client-{client_id}] Sent {msg!r} -> {reply.decode().strip()!r}")
        # Small random-ish delay to interleave clients
        await asyncio.sleep(0.02 * (client_id + 1))

    writer.close()
    await writer.wait_closed()


async def demo_multi_client() -> None:
    """Handle multiple concurrent client connections on one server.

    We start a single echo server, then launch 4 clients simultaneously.
    Each client sends 3 messages. All clients run as concurrent tasks on
    the same event loop -- and the server handles each of them in its own
    coroutine. No threads anywhere.

    This is the key insight of async I/O: one thread, many connections,
    high throughput for I/O-bound work.
    """
    print("=== demo_multi_client ===\n")

    server = await asyncio.start_server(
        _echo_handle_client, "127.0.0.1", 0,
    )
    addr = server.sockets[0].getsockname()
    host, port = addr[0], addr[1]
    print(f"  [server] Listening on {host}:{port}")

    num_clients = 4
    msgs_per_client = 3

    print(f"  Launching {num_clients} clients, "
          f"each sending {msgs_per_client} messages...\n")

    # Launch all clients concurrently
    tasks = [
        asyncio.create_task(
            _run_one_client(cid, host, port, msgs_per_client)
        )
        for cid in range(num_clients)
    ]
    await asyncio.gather(*tasks)

    await asyncio.sleep(0.05)
    server.close()
    await server.wait_closed()

    print(f"\n  All {num_clients} clients finished. "
          f"Total messages exchanged: {num_clients * msgs_per_client}\n")


# ---------------------------------------------------------------------------
# Demo 4: Basic two-way chat
# ---------------------------------------------------------------------------

async def demo_chat_basic() -> None:
    """Simple two-way chat between two coroutines over TCP.

    We set up a server and connect one client to it. Both sides can
    send messages to the other. The server and client alternate sending,
    demonstrating bidirectional communication over streams.

    In a real chat app you would read from stdin and use tasks to
    handle send/receive concurrently. Here we script the conversation
    to keep the demo self-contained and deterministic.
    """
    print("=== demo_chat_basic ===\n")

    conversation_log: list[str] = []

    async def chat_server_handler(
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Server side of the chat."""
        addr = writer.get_extra_info("peername")
        print(f"  [chat-server] Peer connected: {addr}")

        server_replies = [
            "Hey there! How are you?",
            "I am doing well, thanks for asking!",
            "Goodbye, have a great day!",
        ]

        for reply_text in server_replies:
            # Read what the client says
            data = await reader.readline()
            if not data:
                break
            client_msg = data.decode().strip()
            conversation_log.append(f"Client: {client_msg}")
            print(f"  [chat-server] Client said: {client_msg!r}")

            # Send a reply
            writer.write(f"{reply_text}\n".encode())
            await writer.drain()
            conversation_log.append(f"Server: {reply_text}")
            print(f"  [chat-server] Replied:     {reply_text!r}")

        writer.close()
        await writer.wait_closed()

    server = await asyncio.start_server(
        chat_server_handler, "127.0.0.1", 0,
    )
    addr = server.sockets[0].getsockname()
    host, port = addr[0], addr[1]
    print(f"  [chat-server] Listening on {host}:{port}")

    # --- Client side ---
    reader, writer = await asyncio.open_connection(host, port)

    client_messages = [
        "Hi server! This is the client.",
        "Great to hear! What a nice protocol.",
        "Bye! Talk soon.",
    ]

    for msg in client_messages:
        # Client sends
        print(f"  [chat-client] Sending:  {msg!r}")
        writer.write(f"{msg}\n".encode())
        await writer.drain()

        # Client reads server reply
        reply = await reader.readline()
        if not reply:
            break
        server_msg = reply.decode().strip()
        print(f"  [chat-client] Received: {server_msg!r}")

    writer.close()
    await writer.wait_closed()

    await asyncio.sleep(0.05)
    server.close()
    await server.wait_closed()

    # Print the full conversation log
    print(f"\n  --- Conversation transcript ---")
    for line in conversation_log:
        print(f"    {line}")

    print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

async def _main() -> None:
    await demo_echo_server()
    await demo_echo_client()
    await demo_multi_client()
    await demo_chat_basic()

    print("=" * 60)
    print("Key takeaways:")
    print("  - asyncio.start_server spawns a coroutine per client.")
    print("  - asyncio.open_connection returns (StreamReader, StreamWriter).")
    print("  - StreamReader.readline() / read() are awaitable -- they yield")
    print("    control to the event loop while waiting for data.")
    print("  - StreamWriter.write() buffers; drain() flushes the buffer.")
    print("  - Always close the writer and await wait_closed().")
    print("  - Multiple clients are handled concurrently with zero threads.")
    print("  - For real apps, add error handling (ConnectionResetError, etc.)")
    print("    and use asyncio.TaskGroup or gather for structured cleanup.")


if __name__ == "__main__":
    asyncio.run(_main())

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: asyncio streams — the high-level StreamReader/StreamWriter
#   API
#   https://docs.python.org/3/library/asyncio-stream.html
# - Python docs: asyncio.open_connection — TCP client returning a (reader,
#   writer) pair
#   https://docs.python.org/3/library/asyncio-stream.html#asyncio.open_connection
# - Python docs: asyncio.start_server — TCP server that invokes a callback per
#   connection
#   https://docs.python.org/3/library/asyncio-stream.html#asyncio.start_server
# =============================================================================
