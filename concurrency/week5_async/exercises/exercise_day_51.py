"""
Exercise -- Day 51: Async I/O
=============================

Topics: asyncio streams (open_connection / start_server), building an async
        echo server, sending multiple messages from an async client, handling
        many concurrent connections with tasks.

Instructions:
  - Answer the 5 multiple-choice questions (print your answers).
  - Complete the 3 coding exercises below the quiz.
  - Compare your work against the solutions at the bottom of this file.

Prerequisites:
  Python 3.10+  (asyncio is in the standard library)
"""

import asyncio
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ  (print the letter of the correct answer)
# ============================================================================

# Q1: What does `asyncio.start_server(callback, host, port)` return?
#   a) A socket object that must be manually polled for connections
#   b) A Server object that begins accepting connections after `async with`
#      or `serve_forever()`
#   c) A coroutine that blocks the event loop until the server shuts down
#   d) A transport/protocol pair like the low-level loop API

# Q2: When using `reader, writer = await asyncio.open_connection(host, port)`,
#     what kind of objects are `reader` and `writer`?
#   a) Raw socket file descriptors
#   b) asyncio.StreamReader and asyncio.StreamWriter
#   c) io.BufferedReader and io.BufferedWriter
#   d) asyncio.Queue instances for reading and writing

# Q3: Which method on StreamReader should you use to read exactly one line
#     terminated by b'\n'?
#   a) reader.read_line()
#   b) reader.readline()
#   c) reader.readuntil('\n')
#   d) reader.recv()

# Q4: What does `writer.drain()` do?
#   a) Discards all buffered data without sending it
#   b) Blocks the thread until the OS send buffer is empty
#   c) Awaits until the write buffer is flushed to the underlying transport
#   d) Closes the writer and releases the socket

# Q5: If you start an echo server in the same event loop as your client,
#     what makes this possible without threads?
#   a) The server runs on a different CPU core automatically
#   b) asyncio multiplexes I/O: while one task awaits a read, others proceed
#   c) Python spawns a background thread for the server implicitly
#   d) The client and server share the same socket object

quiz_answers = {
    "Q1": "?",
    "Q2": "?",
    "Q3": "?",
    "Q4": "?",
    "Q5": "?",
}

# Uncomment to print your answers:
# for q, a in quiz_answers.items():
#     print(f"{q}: {a}")


# ============================================================================
# EXERCISE 1 -- Async Echo Server
# ============================================================================
# Goal: Build an echo server using asyncio streams.
#
#   1. Write `handle_echo(reader, writer)` -- a callback that:
#      - Reads data in a loop with `await reader.read(1024)`.
#      - If data is empty (client disconnected), break.
#      - Writes the same data back with `writer.write(data)` and
#        `await writer.drain()`.
#      - After the loop, closes the writer.
#
#   2. Write `run_echo_server(host, port, started_event)`:
#      - Starts the server with asyncio.start_server.
#      - Sets started_event so callers know the server is ready.
#      - Serves using `async with server: await server.serve_forever()`.
#
# Do NOT run it yet -- Exercise 3 ties everything together.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 2 -- Client That Sends Multiple Messages
# ============================================================================
# Goal: Write an async client that connects, sends several messages, and
#       verifies the echoed responses.
#
#   1. Write `echo_client(host, port, messages)` where `messages` is a list
#      of strings (e.g. ["hello", "async", "world"]).
#
#   2. Open a connection with asyncio.open_connection.
#
#   3. For each message:
#      - Encode it, add a newline, and send via writer.write + drain.
#      - Read the echo back with reader.readline().
#      - Append the decoded, stripped response to a results list.
#
#   4. Close the writer and return the results list.
#
# Do NOT run it yet -- Exercise 3 ties everything together.

# YOUR CODE HERE


# ============================================================================
# EXERCISE 3 -- Handle Concurrent Connections
# ============================================================================
# Goal: Run server and multiple clients in the same event loop.
#
#   1. Write `main_exercise()` that:
#      - Creates an asyncio.Event called `started`.
#      - Starts the echo server as a background task on 127.0.0.1:9876.
#      - Awaits the started event so the server is ready.
#      - Launches 3 concurrent echo_client tasks using asyncio.gather, each
#        with a different list of messages:
#          Client A: ["alpha", "bravo"]
#          Client B: ["charlie", "delta", "echo"]
#          Client C: ["foxtrot"]
#      - Collects results from gather and prints them.
#      - Asserts each client got its own messages echoed back correctly.
#      - Cancels the server task and handles CancelledError gracefully.
#
# Run it:  asyncio.run(main_exercise())

# YOUR CODE HERE


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _run_solutions():
    """Uncomment the call at the bottom of the file to verify."""

    # -- Quiz Answers --
    print("=" * 50)
    print("QUIZ SOLUTIONS")
    print("=" * 50)
    solutions = {"Q1": "b", "Q2": "b", "Q3": "b", "Q4": "c", "Q5": "b"}
    for q, a in solutions.items():
        print(f"  {q}: {a}")
    print()

    # -- Exercise 1 Solution --
    print("=" * 50)
    print("EXERCISE 1 SOLUTION -- Echo Server")
    print("=" * 50)

    async def handle_echo(reader, writer):
        addr = writer.get_extra_info("peername")
        print(f"  Server: connection from {addr}")
        while True:
            data = await reader.read(1024)
            if not data:
                break
            writer.write(data)
            await writer.drain()
        writer.close()
        await writer.wait_closed()
        print(f"  Server: {addr} disconnected")

    async def run_echo_server(host, port, started_event):
        server = await asyncio.start_server(handle_echo, host, port)
        started_event.set()
        print(f"  Server: listening on {host}:{port}")
        async with server:
            await server.serve_forever()

    print("  handle_echo and run_echo_server defined")
    print()

    # -- Exercise 2 Solution --
    print("=" * 50)
    print("EXERCISE 2 SOLUTION -- Multi-Message Client")
    print("=" * 50)

    async def echo_client(host, port, messages):
        reader, writer = await asyncio.open_connection(host, port)
        results = []
        for msg in messages:
            writer.write((msg + "\n").encode())
            await writer.drain()
            response = await reader.readline()
            results.append(response.decode().strip())
        writer.close()
        await writer.wait_closed()
        return results

    print("  echo_client defined")
    print()

    # -- Exercise 3 Solution --
    print("=" * 50)
    print("EXERCISE 3 SOLUTION -- Concurrent Connections")
    print("=" * 50)

    async def main_exercise():
        host, port = "127.0.0.1", 9876
        started = asyncio.Event()

        server_task = asyncio.create_task(run_echo_server(host, port, started))
        await started.wait()

        messages_a = ["alpha", "bravo"]
        messages_b = ["charlie", "delta", "echo"]
        messages_c = ["foxtrot"]

        results_a, results_b, results_c = await asyncio.gather(
            echo_client(host, port, messages_a),
            echo_client(host, port, messages_b),
            echo_client(host, port, messages_c),
        )

        print(f"  Client A got: {results_a}")
        print(f"  Client B got: {results_b}")
        print(f"  Client C got: {results_c}")

        assert results_a == messages_a, f"Expected {messages_a}, got {results_a}"
        assert results_b == messages_b, f"Expected {messages_b}, got {results_b}"
        assert results_c == messages_c, f"Expected {messages_c}, got {results_c}"
        print("  All assertions passed: every client received correct echoes")

        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            print("  Server shut down gracefully")

    asyncio.run(main_exercise())
    print()

    print("All solutions executed successfully.")


# ============================================================================
# MAIN
# ============================================================================

if __name__ == "__main__":
    print("Day 35 -- Async I/O\n")
    print("Uncomment _run_solutions() below to check your answers.\n")
    # _run_solutions()
