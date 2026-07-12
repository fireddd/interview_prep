#!/usr/bin/env python3
"""
===============================================================================
 DAY 49 - SIGNALS: Kernel-to-Userspace Asynchronous Notifications
===============================================================================

 OS Internals Learning Curriculum - Phase 6: I/O and Filesystems
 Target: HFT / Systems Programming Interviews

===============================================================================
 THEORY: WHAT ARE SIGNALS?
===============================================================================

 Signals are software interrupts delivered to a process by the kernel.
 They are the oldest IPC mechanism in Unix, used for:
   - Process termination (SIGTERM, SIGKILL)
   - Error notification (SIGSEGV, SIGFPE, SIGPIPE)
   - Child process management (SIGCHLD)
   - User-defined communication (SIGUSR1, SIGUSR2)
   - Timer expiration (SIGALRM)

===============================================================================
 SIGNAL DELIVERY MECHANISM
===============================================================================

 When a signal is sent to a process (via kill(), the kernel, or hardware):

  1. Kernel sets a PENDING BIT in the process's task_struct
  2. If the signal is BLOCKED (in the signal mask), it stays pending
  3. On return to userspace (syscall return, interrupt return, context switch),
     the kernel checks for pending, unblocked signals
  4. If found, the kernel modifies the process's stack to execute the handler
  5. After the handler returns, execution resumes where it was interrupted

  ┌─────────────────────────────────────────────────────────────────────┐
  │                  SIGNAL DELIVERY PATH                              │
  │                                                                    │
  │  ┌──────────┐    kill(pid, sig)    ┌──────────────────────┐        │
  │  │  Sender  │ ──────────────────>  │      KERNEL          │        │
  │  │ Process  │                      │                      │        │
  │  └──────────┘                      │  1. Set pending bit  │        │
  │                                    │     in target's      │        │
  │  ┌──────────┐                      │     task_struct      │        │
  │  │ Hardware │  (e.g., SIGSEGV)     │                      │        │
  │  │  fault   │ ──────────────────>  │  2. Check signal     │        │
  │  └──────────┘                      │     mask (blocked?)  │        │
  │                                    │                      │        │
  │  ┌──────────┐  Ctrl+C (SIGINT)     │  3. On return to     │        │
  │  │ Terminal │ ──────────────────>  │     userspace:       │        │
  │  │  driver  │                      │     deliver signal   │        │
  │  └──────────┘                      └──────────┬───────────┘        │
  │                                               │                    │
  │                                               v                    │
  │                                    ┌──────────────────────┐        │
  │                                    │   TARGET PROCESS     │        │
  │                                    │                      │        │
  │                                    │  ┌────────────────┐  │        │
  │                                    │  │ Signal Handler │  │        │
  │                                    │  │ (runs on proc  │  │        │
  │                                    │  │  stack or alt   │  │        │
  │                                    │  │  signal stack)  │  │        │
  │                                    │  └───────┬────────┘  │        │
  │                                    │          │            │        │
  │                                    │          v            │        │
  │                                    │  Resume normal       │        │
  │                                    │  execution           │        │
  │                                    └──────────────────────┘        │
  └─────────────────────────────────────────────────────────────────────┘

===============================================================================
 SIGNAL TYPES (KEY ONES)
===============================================================================

  Signal    │ Number │ Default Action │ Description
  ──────────┼────────┼────────────────┼──────────────────────────────────
  SIGTERM   │   15   │ Terminate      │ Graceful termination request
  SIGKILL   │    9   │ Terminate      │ Forced kill (CANNOT be caught)
  SIGINT    │    2   │ Terminate      │ Interrupt (Ctrl+C)
  SIGSTOP   │   19   │ Stop           │ Pause process (CANNOT be caught)
  SIGCONT   │   18   │ Continue       │ Resume stopped process
  SIGSEGV   │   11   │ Core dump      │ Segmentation fault
  SIGPIPE   │   13   │ Terminate      │ Write to broken pipe/socket
  SIGUSR1   │   10   │ Terminate      │ User-defined signal 1
  SIGUSR2   │   12   │ Terminate      │ User-defined signal 2
  SIGCHLD   │   17   │ Ignore         │ Child process status change
  SIGALRM   │   14   │ Terminate      │ Alarm timer expired
  SIGBUS    │    7   │ Core dump      │ Bus error (alignment fault)
  SIGFPE    │    8   │ Core dump      │ Floating-point exception

  NOTE: Signal numbers vary between architectures; use names, not numbers.

===============================================================================
 signal() vs sigaction()
===============================================================================

  signal():
    - Simple but UNRELIABLE across platforms
    - On some systems, handler resets to SIG_DFL after each delivery
    - No control over signal mask during handler execution
    - Race condition: signal can arrive between handler reset and re-install

  sigaction():
    - PREFERRED: portable, reliable, more control
    - SA_RESTART flag: automatically restart interrupted slow syscalls
    - SA_SIGINFO: pass extra info (sender PID, fault address) to handler
    - SA_NODEFER: don't block the signal during its own handler
    - Specifies which signals to block during handler execution

  Python's signal module uses sigaction() internally on modern systems.

===============================================================================
 ASYNC-SIGNAL-SAFE FUNCTIONS
===============================================================================

  A signal handler can interrupt ANY function mid-execution, including
  malloc(), printf(), or mutex lock/unlock. If the handler calls the same
  function, you get:
    - Deadlock (re-entering a locked mutex)
    - Heap corruption (re-entering malloc)
    - Undefined behavior

  SAFE to call from signal handlers:
    _exit(), write(), read(), close(), signal(), kill(),
    getpid(), fork(), execve(), wait(), open(), dup2()

  NOT SAFE (will cause bugs in production):
    printf(), fprintf(), malloc(), free(), pthread_mutex_lock(),
    syslog(), strtok(), localtime(), any stdio function

  In Python: signal handlers run between bytecode instructions, not truly
  asynchronously, so the rules are relaxed. But in C/C++ HFT code, this
  is a critical concern.

===============================================================================
 signalfd (LINUX ONLY)
===============================================================================

  signalfd() creates a file descriptor that can be used to accept signals.
  This makes signals compatible with poll/epoll/select event loops.

    1. Block the target signals with pthread_sigmask
    2. Create a signalfd for those signals
    3. Read signal info from the fd in your event loop

  Advantages:
    - No async-signal-safety issues (handled synchronously in event loop)
    - Integrates with epoll-based event loops (common in HFT)
    - Signal info available as a struct (sender PID, signal number, etc.)

  Not available on macOS; use kqueue's EVFILT_SIGNAL instead.

===============================================================================
 SIGNAL MASKS
===============================================================================

  Each thread has a signal mask: a set of signals currently blocked.
  Blocked signals are held pending until unblocked.

    pthread_sigmask(SIG_BLOCK, &set, &old)   - add signals to mask
    pthread_sigmask(SIG_UNBLOCK, &set, &old) - remove from mask
    pthread_sigmask(SIG_SETMASK, &set, &old) - replace mask entirely

  In Python: signal.pthread_sigmask() (Unix only, Python 3.3+)

  Key rule: A child thread inherits the signal mask of the thread that
  created it. fork() also inherits the mask.

===============================================================================
 HFT RELEVANCE
===============================================================================

  1. MULTI-THREADED SIGNAL DELIVERY
     A process-directed signal is delivered to an arbitrary thread that
     hasn't blocked it. Non-deterministic. Best practice: block signals
     in all threads, dedicate one thread to signal handling.

  2. ASYNC-SIGNAL-SAFETY IN HANDLERS
     An HFT system calling malloc or printf in a signal handler can
     deadlock under load. Use write() for logging, set a flag, or
     use signalfd.

  3. SIGPIPE AND NETWORK PROGRAMS
     When a trading connection drops, writing to the socket sends SIGPIPE,
     which kills the process by default. ALWAYS ignore SIGPIPE in
     network programs: signal(SIGPIPE, SIG_IGN).

  4. GRACEFUL SHUTDOWN
     SIGTERM handler must: cancel pending orders, close positions, flush
     logs, close connections, then exit. Timeout with SIGALRM as backstop.

  5. signalfd FOR EVENT LOOPS
     In epoll-based HFT systems, signalfd lets you handle signals in the
     same event loop as market data, orders, and timers. No separate
     signal-handling thread needed.

===============================================================================
 INTERVIEW Q&A
===============================================================================

  Q1: "Why are signals problematic in multi-threaded programs?"

  A1: A process-directed signal (e.g., kill(pid, SIGTERM)) is delivered to
      an ARBITRARY thread that hasn't blocked the signal. This makes signal
      handling non-deterministic -- you can't predict which thread runs the
      handler. Best practice: block all signals in all worker threads using
      pthread_sigmask(SIG_BLOCK, ...) and either:
        (a) Dedicate one thread to sigwait()/sigwaitinfo(), or
        (b) Use signalfd() + epoll in the event loop thread.
      Thread-directed signals (pthread_kill) go to a specific thread but
      are rarely used for process lifecycle events.

  Q2: "What's async-signal-safe and why does it matter?"

  A2: A signal handler can interrupt ANY instruction, including the middle
      of malloc() or printf(). If the handler calls the same function:
        - malloc: heap metadata corrupted, or deadlock on its internal lock
        - printf: stdio buffer corrupted, or deadlock on the stream lock
      Only functions listed in signal-safety(7) are safe: write(), _exit(),
      signal(), etc. In practice, signal handlers should just set a volatile
      sig_atomic_t flag and return. The main loop checks the flag.

  Q3: "How would you handle signals in an event-driven HFT system?"

  A3: Use signalfd() (Linux) or kqueue EVFILT_SIGNAL (macOS) to convert
      signals into file descriptor events. Steps:
        1. Block SIGTERM, SIGINT, etc. with pthread_sigmask
        2. Create signalfd for those signals
        3. Add the fd to your epoll/kqueue event loop
        4. When the fd becomes readable, read the signal info and handle
           it synchronously -- no async-signal-safety concerns at all
      This fits perfectly with the event-loop architecture used in HFT
      for handling market data, orders, and timers.

  Q4: "What happens if you ignore SIGPIPE?"

  A4: When SIGPIPE is ignored (signal(SIGPIPE, SIG_IGN) or SIG_IGN via
      sigaction), writing to a broken pipe or closed socket returns -1
      with errno set to EPIPE instead of killing the process. This is
      ESSENTIAL for any network server/client:
        - Without handling: one dropped connection kills the entire
          trading system
        - With SIG_IGN: you get an error return, log it, reconnect
      Every production network program should ignore SIGPIPE on startup.

  Q5: "Explain the difference between signal() and sigaction()."

  A5: signal() is the original, simple API, but has portability issues:
        - On System V, the handler resets to SIG_DFL after each delivery
          (race condition between delivery and re-installation)
        - No control over which signals are blocked during handler execution
        - No way to get extra info (sender PID, fault address)
      sigaction() is the modern, portable, reliable API:
        - Handler stays installed (no reset race)
        - SA_RESTART: auto-restart interrupted syscalls (read, write, etc.)
        - SA_SIGINFO: receive siginfo_t with sender PID, uid, fault addr
        - sa_mask: specify which signals to block during handler execution
      Always use sigaction() in production code.

  Q6: "How does sigaltstack work and when would you use it?"

  A6: sigaltstack() sets up an alternate signal stack for signal handlers.
      Normally, signal handlers run on the interrupted thread's stack.
      If the stack overflows (SIGSEGV due to stack overflow), the handler
      for SIGSEGV can't run because there's no stack space. With an
      alternate signal stack:
        1. Allocate a separate memory region (typically SIGSTKSZ bytes)
        2. Register it with sigaltstack()
        3. Set SA_ONSTACK in sigaction flags
      The handler runs on the alternate stack, so it can handle stack
      overflow gracefully -- log the error and exit cleanly.

===============================================================================
"""

import signal
import os
import sys
import time
import struct
import threading
import multiprocessing

# ---------------------------------------------------------------------------
# Utility: platform detection
# ---------------------------------------------------------------------------
IS_MACOS = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")


def section_header(title: str) -> None:
    """Print a formatted section header."""
    width = 72
    print("\n" + "=" * width)
    print(f"  {title}")
    print("=" * width)


# ===========================================================================
# DEMO 1: Signal Handlers -- SIGTERM, SIGUSR1, SIGUSR2
# ===========================================================================

def demo_signal_handlers():
    """
    Install custom signal handlers for SIGTERM, SIGUSR1, and SIGUSR2.
    Fork a child that sends signals to the parent and observe delivery.

    Key points:
      - signal.signal() installs a Python-level handler
      - The handler receives (signum, frame)
      - The handler runs in the main thread (Python limitation)
    """
    section_header("DEMO 1: Signal Handler Installation and Delivery")

    print("""
    This demo installs handlers for SIGUSR1, SIGUSR2, and SIGTERM,
    then forks a child process that sends those signals to the parent.

    Signal delivery order is NOT guaranteed by POSIX when multiple
    signals are pending simultaneously.
    """)

    # Track which signals we received and in what order
    received_signals = []

    def handler_sigusr1(signum, frame):
        received_signals.append("SIGUSR1")
        # write() is async-signal-safe; print() is NOT (but OK in Python)
        os.write(sys.stdout.fileno(), b"  [HANDLER] Received SIGUSR1\n")

    def handler_sigusr2(signum, frame):
        received_signals.append("SIGUSR2")
        os.write(sys.stdout.fileno(), b"  [HANDLER] Received SIGUSR2\n")

    def handler_sigterm(signum, frame):
        received_signals.append("SIGTERM")
        os.write(sys.stdout.fileno(), b"  [HANDLER] Received SIGTERM (graceful termination request)\n")

    # Install handlers
    old_usr1 = signal.signal(signal.SIGUSR1, handler_sigusr1)
    old_usr2 = signal.signal(signal.SIGUSR2, handler_sigusr2)
    old_term = signal.signal(signal.SIGTERM, handler_sigterm)

    parent_pid = os.getpid()
    print(f"  Parent PID: {parent_pid}")
    print(f"  Handlers installed for SIGUSR1, SIGUSR2, SIGTERM")
    print()

    # Fork a child to send signals
    pid = os.fork()

    if pid == 0:
        # ----- CHILD PROCESS -----
        time.sleep(0.1)  # Let parent settle

        print(f"  [Child {os.getpid()}] Sending SIGUSR1 to parent {parent_pid}")
        os.kill(parent_pid, signal.SIGUSR1)
        time.sleep(0.1)

        print(f"  [Child {os.getpid()}] Sending SIGUSR2 to parent {parent_pid}")
        os.kill(parent_pid, signal.SIGUSR2)
        time.sleep(0.1)

        print(f"  [Child {os.getpid()}] Sending SIGTERM to parent {parent_pid}")
        os.kill(parent_pid, signal.SIGTERM)

        os._exit(0)
    else:
        # ----- PARENT PROCESS -----
        # Wait for child to finish
        os.waitpid(pid, 0)
        time.sleep(0.2)  # Allow last signal delivery

        print(f"\n  Signals received in order: {received_signals}")
        print(f"  Total signals handled: {len(received_signals)}")

        # Restore original handlers
        signal.signal(signal.SIGUSR1, old_usr1)
        signal.signal(signal.SIGUSR2, old_usr2)
        signal.signal(signal.SIGTERM, old_term)

    print("\n  KEY TAKEAWAY: signal.signal() installs a handler that persists")
    print("  across deliveries (Python uses sigaction internally).")
    print("  In old C signal(), the handler would reset to SIG_DFL after each delivery.")


# ===========================================================================
# DEMO 2: Signal Masking -- Block, Send, Unblock
# ===========================================================================

def demo_signal_masking():
    """
    Demonstrate signal masking: block SIGUSR1, send it (it stays pending),
    then unblock it and observe delivery.

    Requires Python 3.3+ for signal.pthread_sigmask().
    """
    section_header("DEMO 2: Signal Masking (Block, Send, Unblock)")

    if not hasattr(signal, 'pthread_sigmask'):
        print("  signal.pthread_sigmask() not available (requires Python 3.3+ on Unix)")
        return

    print("""
    Signal masking controls which signals a thread will accept.
    Blocked signals are held PENDING until unblocked.

    Sequence:
      1. Block SIGUSR1
      2. Send SIGUSR1 to self (it pends)
      3. Check pending signals
      4. Unblock SIGUSR1 -- it is delivered immediately
    """)

    delivered = []

    def handler(signum, frame):
        delivered.append(time.monotonic())
        os.write(sys.stdout.fileno(), b"  [HANDLER] SIGUSR1 delivered after unblock!\n")

    old_handler = signal.signal(signal.SIGUSR1, handler)

    # Step 1: Block SIGUSR1
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})
    print("  Step 1: SIGUSR1 is now BLOCKED")

    # Step 2: Send SIGUSR1 to self
    send_time = time.monotonic()
    os.kill(os.getpid(), signal.SIGUSR1)
    print("  Step 2: Sent SIGUSR1 to self (signal is now PENDING)")

    # Step 3: Check pending signals
    pending = signal.sigpending()
    sigusr1_pending = signal.SIGUSR1 in pending
    print(f"  Step 3: Pending signals: {pending}")
    print(f"          SIGUSR1 pending? {sigusr1_pending}")

    # Small pause to prove the signal doesn't fire while blocked
    time.sleep(0.2)
    print(f"  (Waited 200ms -- handler has NOT fired yet, signal still pending)")
    assert len(delivered) == 0, "Signal should not have been delivered while blocked"

    # Step 4: Unblock SIGUSR1
    print("  Step 4: Unblocking SIGUSR1...")
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1})

    # The handler runs synchronously during the unblock call in Python
    time.sleep(0.05)
    if delivered:
        latency_ms = (delivered[0] - send_time) * 1000
        print(f"  Signal was pending for ~{latency_ms:.1f}ms before delivery")

    # Restore
    signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)
    signal.signal(signal.SIGUSR1, old_handler)

    print("""
    KEY TAKEAWAY: Blocked signals don't disappear -- they stay pending.
    Standard (non-realtime) signals don't queue: if you send SIGUSR1
    five times while blocked, only ONE delivery occurs on unblock.
    Real-time signals (SIGRTMIN..SIGRTMAX) DO queue.
    """)


# ===========================================================================
# DEMO 3: SIGCHLD Handling for Child Process Management
# ===========================================================================

def demo_sigchld_handling():
    """
    Demonstrate SIGCHLD: the kernel sends SIGCHLD to a parent when a
    child process terminates, stops, or resumes.

    Without handling SIGCHLD, terminated children become zombies until
    the parent calls wait(). A SIGCHLD handler can reap them immediately.
    """
    section_header("DEMO 3: SIGCHLD for Child Process Management")

    print("""
    When a child process exits, the kernel sends SIGCHLD to the parent.
    The parent must call wait()/waitpid() to reap the child and free
    its process table entry. Otherwise, the child becomes a ZOMBIE.

    In HFT: child processes may run risk checks, data feeds, or
    auxiliary services. SIGCHLD handling ensures clean reaping.
    """)

    reaped_children = []

    def sigchld_handler(signum, frame):
        """Reap all terminated children (may be multiple)."""
        while True:
            try:
                pid, status = os.waitpid(-1, os.WNOHANG)
                if pid == 0:
                    break  # No more children to reap
                exit_code = os.WEXITSTATUS(status) if os.WIFEXITED(status) else -1
                reaped_children.append((pid, exit_code))
                msg = f"  [SIGCHLD] Reaped child PID {pid}, exit code {exit_code}\n"
                os.write(sys.stdout.fileno(), msg.encode())
            except ChildProcessError:
                break  # No children

    old_handler = signal.signal(signal.SIGCHLD, sigchld_handler)

    print("  SIGCHLD handler installed. Forking child processes...\n")

    # Fork several children that exit with different codes
    child_pids = []
    for i in range(3):
        pid = os.fork()
        if pid == 0:
            # Child: do brief work, exit with unique code
            time.sleep(0.1 * (i + 1))
            os._exit(42 + i)
        else:
            child_pids.append(pid)
            print(f"  Forked child {i+1}: PID {pid} (will exit with code {42+i})")

    print(f"\n  Parent waiting for children to terminate...")

    # Wait for all children to be reaped
    deadline = time.monotonic() + 3.0
    while len(reaped_children) < 3 and time.monotonic() < deadline:
        time.sleep(0.1)

    print(f"\n  Total children reaped: {len(reaped_children)}")
    for pid, code in reaped_children:
        print(f"    PID {pid} exited with code {code}")

    # Verify no zombies remain
    for cpid in child_pids:
        try:
            os.waitpid(cpid, os.WNOHANG)
        except ChildProcessError:
            pass  # Already reaped -- good

    signal.signal(signal.SIGCHLD, old_handler)

    print("""
    KEY TAKEAWAY: The SIGCHLD handler must loop with WNOHANG because
    multiple children can exit before the handler runs (signals don't
    queue for standard signals). One SIGCHLD may represent N exits.

    ZOMBIE PREVENTION SHORTCUT (Linux): setting SIGCHLD to SIG_IGN
    causes the kernel to auto-reap children. But you lose the ability
    to check their exit status.
    """)


# ===========================================================================
# DEMO 4: Signals in Multi-Threaded Programs
# ===========================================================================

def demo_multithreaded_signals():
    """
    Show which thread receives a process-directed signal in a
    multi-threaded program. Demonstrates the non-determinism and
    the recommended pattern: block signals in all threads except one.
    """
    section_header("DEMO 4: Signals in Multi-Threaded Programs")

    print("""
    POSIX rule: A process-directed signal is delivered to ANY thread
    that doesn't have the signal blocked. This is NON-DETERMINISTIC.

    Recommended pattern for HFT systems:
      1. Block signals in the main thread BEFORE creating worker threads
      2. Worker threads inherit the blocked mask
      3. One dedicated thread calls sigwait() or reads signalfd()

    Python limitation: signal handlers can only be set in the main thread.
    Python delivers signals to the main thread. This demo shows the
    pattern conceptually using threading + signal masking.
    """)

    if not hasattr(signal, 'pthread_sigmask'):
        print("  signal.pthread_sigmask() not available. Skipping.")
        return

    handler_thread_id = []

    def usr1_handler(signum, frame):
        tid = threading.current_thread().name
        handler_thread_id.append(tid)
        msg = f"  [HANDLER] SIGUSR1 received in thread: {tid}\n"
        os.write(sys.stdout.fileno(), msg.encode())

    old_handler = signal.signal(signal.SIGUSR1, usr1_handler)

    # --- Sub-demo A: Signal with no masking ---
    print("  --- Sub-demo A: Default behavior (no masking) ---")
    print("  In Python, signals always go to the main thread.\n")

    barrier = threading.Barrier(2)

    def worker_no_mask():
        barrier.wait()
        time.sleep(0.5)

    t = threading.Thread(target=worker_no_mask, name="WorkerThread-A")
    t.start()
    barrier.wait()

    os.kill(os.getpid(), signal.SIGUSR1)
    time.sleep(0.1)
    t.join()

    if handler_thread_id:
        print(f"  Signal was handled by: {handler_thread_id[-1]}")
    print()

    # --- Sub-demo B: Dedicated signal-handling pattern ---
    print("  --- Sub-demo B: Dedicated signal-handling thread pattern ---")
    print("  Block SIGUSR1 in main thread, unblock only in signal thread.\n")

    signal_received = threading.Event()

    def signal_handler_thread():
        """Dedicated thread that waits for signals."""
        # Unblock SIGUSR1 only in this thread
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1})

        # In C, you'd use sigwait() here. In Python, we just wait.
        print(f"  [SignalThread] Waiting for signals (TID: {threading.current_thread().name})")
        signal_received.wait(timeout=2.0)
        print(f"  [SignalThread] Done.")

    # Block SIGUSR1 in main thread (inherited by new threads)
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})

    # The Python signal handler that sets the event
    def usr1_handler_v2(signum, frame):
        tid = threading.current_thread().name
        handler_thread_id.append(tid)
        msg = f"  [HANDLER v2] SIGUSR1 in thread: {tid}\n"
        os.write(sys.stdout.fileno(), msg.encode())
        signal_received.set()

    signal.signal(signal.SIGUSR1, usr1_handler_v2)

    sig_thread = threading.Thread(target=signal_handler_thread, name="SignalThread")
    sig_thread.start()
    time.sleep(0.2)

    # Send signal to self
    print(f"  [Main] Sending SIGUSR1 to self...")
    os.kill(os.getpid(), signal.SIGUSR1)
    time.sleep(0.3)

    # In Python, the signal still goes to main thread due to CPython internals
    # But in C/C++, the signal thread would receive it
    signal_received.set()  # Ensure thread exits
    sig_thread.join()

    # Unblock and restore
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1})
    signal.signal(signal.SIGUSR1, old_handler)

    print("""
    KEY TAKEAWAY (for C/C++ HFT code):
      In C, process-directed signals go to ANY unblocked thread.
      Pattern: block all signals early, dedicate one thread to handle them.
      In Python, signals always go to the main thread (CPython limitation).

    In a C++ HFT system:
      // In main(), before creating any threads:
      sigset_t set;
      sigfillset(&set);
      pthread_sigmask(SIG_BLOCK, &set, NULL);

      // Then create worker threads (they inherit the mask)
      // Then create ONE signal thread that calls:
      sigwait(&set, &sig);
    """)


# ===========================================================================
# DEMO 5: Graceful Shutdown Handler
# ===========================================================================

def demo_graceful_shutdown():
    """
    Implement a graceful shutdown pattern using SIGTERM and SIGINT.

    This simulates an HFT trading system that:
      1. Receives SIGTERM/SIGINT
      2. Stops accepting new orders
      3. Cancels pending orders
      4. Flushes logs
      5. Closes connections
      6. Exits cleanly

    Uses the 'set a flag' pattern which is async-signal-safe.
    """
    section_header("DEMO 5: Graceful Shutdown Handler (HFT Pattern)")

    print("""
    In HFT systems, abrupt termination can leave:
      - Open positions unhedged
      - Pending orders in the market
      - Log buffers unflushed
      - Connections in half-open state

    The graceful shutdown pattern:
      1. SIGTERM/SIGINT handler sets a shutdown flag
      2. Main event loop checks the flag each iteration
      3. Shutdown sequence runs deterministically in main context
      4. SIGALRM as a backstop: if shutdown takes too long, force exit
    """)

    class TradingSystem:
        """Simulated trading system with graceful shutdown."""

        def __init__(self):
            self.running = True
            self.shutdown_requested = False
            self.orders_processed = 0
            self.pending_orders = ["ORD-001", "ORD-002", "ORD-003"]
            self.connections = ["MktData-NYSE", "MktData-CME", "OrderGW-1"]
            self.log_buffer = []

        def signal_handler(self, signum, frame):
            """
            Signal handler: ONLY sets a flag.
            No malloc, no printf, no mutex -- async-signal-safe pattern.
            """
            sig_name = signal.Signals(signum).name
            # os.write is async-signal-safe
            os.write(sys.stdout.fileno(),
                     f"\n  [SIGNAL] Received {sig_name} -- initiating shutdown\n".encode())
            self.shutdown_requested = True

        def alarm_handler(self, signum, frame):
            """Backstop: force exit if shutdown takes too long."""
            os.write(sys.stdout.fileno(),
                     b"\n  [ALARM] Shutdown timeout! Forcing exit.\n")
            os._exit(1)

        def process_order(self):
            """Simulate processing a market order."""
            self.orders_processed += 1
            self.log_buffer.append(f"Processed order #{self.orders_processed}")

        def shutdown(self):
            """
            Deterministic shutdown sequence.
            Runs in main context -- can safely use printf, malloc, etc.
            """
            print("\n  === SHUTDOWN SEQUENCE INITIATED ===")

            # Set alarm backstop (5 seconds to complete shutdown)
            signal.alarm(5)

            # Step 1: Stop accepting new orders
            self.running = False
            print("  [1/4] Stopped accepting new orders")

            # Step 2: Cancel pending orders
            for order_id in self.pending_orders:
                print(f"  [2/4] Canceling order: {order_id}")
                time.sleep(0.05)  # Simulate cancel latency
            self.pending_orders.clear()
            print("  [2/4] All pending orders canceled")

            # Step 3: Flush logs
            print(f"  [3/4] Flushing {len(self.log_buffer)} log entries")
            self.log_buffer.clear()
            print("  [3/4] Logs flushed")

            # Step 4: Close connections
            for conn in self.connections:
                print(f"  [4/4] Closing connection: {conn}")
                time.sleep(0.02)  # Simulate close latency
            self.connections.clear()
            print("  [4/4] All connections closed")

            # Cancel the alarm backstop
            signal.alarm(0)

            print("  === SHUTDOWN COMPLETE ===\n")

        def run(self):
            """Main event loop."""
            print("  Trading system starting...")
            print(f"  Pending orders: {self.pending_orders}")
            print(f"  Active connections: {self.connections}")
            print()

            iteration = 0
            while self.running and not self.shutdown_requested:
                # Simulate event loop iteration
                self.process_order()
                iteration += 1

                if iteration % 5 == 0:
                    print(f"  [LOOP] Iteration {iteration}, "
                          f"orders processed: {self.orders_processed}")

                time.sleep(0.05)

                # For demo: trigger shutdown after some iterations
                if iteration >= 15:
                    # Simulate receiving SIGTERM
                    os.kill(os.getpid(), signal.SIGTERM)

            if self.shutdown_requested:
                self.shutdown()

    # Set up the trading system
    system = TradingSystem()

    # Install signal handlers
    old_term = signal.signal(signal.SIGTERM, system.signal_handler)
    old_int = signal.signal(signal.SIGINT, system.signal_handler)
    old_alrm = signal.signal(signal.SIGALRM, system.alarm_handler)

    # Run the system
    system.run()

    print(f"  Final stats: {system.orders_processed} orders processed")

    # Restore handlers
    signal.signal(signal.SIGTERM, old_term)
    signal.signal(signal.SIGINT, old_int)
    signal.signal(signal.SIGALRM, old_alrm)

    print("""
    KEY TAKEAWAY: The signal handler only sets a flag (async-signal-safe).
    All cleanup runs in the main context where it's safe to use any function.
    SIGALRM provides a backstop against hung shutdown sequences.

    In production C++ HFT:
      volatile sig_atomic_t shutdown_flag = 0;
      void handler(int) { shutdown_flag = 1; }
      // Main loop: while (!shutdown_flag) { process_events(); }
    """)


# ===========================================================================
# BONUS: SIGPIPE Handling for Network Programs
# ===========================================================================

def demo_sigpipe_handling():
    """
    Show why SIGPIPE must be handled in network programs.
    Creates a pipe, closes the read end, and writes to it.
    Without SIG_IGN, this would kill the process.
    """
    section_header("BONUS: SIGPIPE Handling for Network Programs")

    print("""
    SIGPIPE is sent when a process writes to a pipe/socket whose read
    end is closed. Default action: terminate the process.

    In an HFT system, a dropped exchange connection would kill the
    entire trading engine if SIGPIPE is not handled.
    """)

    # Ignore SIGPIPE
    old_handler = signal.signal(signal.SIGPIPE, signal.SIG_IGN)

    # Create a pipe and close the read end
    read_fd, write_fd = os.pipe()
    os.close(read_fd)

    print("  Created pipe, closed read end.")
    print("  SIGPIPE is set to SIG_IGN (ignored).")
    print("  Attempting to write to broken pipe...")

    try:
        os.write(write_fd, b"Hello, broken pipe!")
        print("  ERROR: Write should have failed")
    except BrokenPipeError as e:
        print(f"  Got BrokenPipeError: {e}")
        print("  Process survived! (Without SIG_IGN, we'd be dead)")
    except OSError as e:
        import errno
        if e.errno == errno.EPIPE:
            print(f"  Got EPIPE error: {e}")
            print("  Process survived! (Without SIG_IGN, we'd be dead)")
        else:
            raise
    finally:
        try:
            os.close(write_fd)
        except OSError:
            pass

    signal.signal(signal.SIGPIPE, old_handler)

    print("""
    PRODUCTION PATTERN (C/C++):
      // At program startup, before any socket operations:
      signal(SIGPIPE, SIG_IGN);
      // OR per-socket: use MSG_NOSIGNAL flag with send()
      // OR per-socket: set SO_NOSIGPIPE option (macOS/BSD)
    """)


# ===========================================================================
# PLATFORM INFO: macOS vs Linux Differences
# ===========================================================================

def show_platform_info():
    """Display platform-specific signal behavior differences."""
    section_header("Platform Info: macOS vs Linux Signal Differences")

    print(f"  Current platform: {sys.platform}")
    print(f"  Python version: {sys.version.split()[0]}")
    print()

    print("  ┌────────────────────────┬──────────────────┬──────────────────┐")
    print("  │ Feature                │ Linux            │ macOS            │")
    print("  ├────────────────────────┼──────────────────┼──────────────────┤")
    print("  │ signalfd()             │ Available        │ NOT available    │")
    print("  │ kqueue EVFILT_SIGNAL   │ NOT available    │ Available        │")
    print("  │ Real-time signals      │ SIGRTMIN-SIGRTMAX│ NOT available    │")
    print("  │ pthread_sigmask()      │ Available        │ Available        │")
    print("  │ sigwait()              │ Available        │ Available        │")
    print("  │ SA_RESTART             │ Available        │ Available        │")
    print("  │ SIG_IGN for SIGCHLD    │ Auto-reaps       │ Auto-reaps       │")
    print("  │ Signal numbers         │ May differ       │ May differ       │")
    print("  └────────────────────────┴──────────────────┴──────────────────┘")
    print()

    # Show actual signal numbers on this platform
    print("  Signal numbers on this platform:")
    for sig_name in ['SIGTERM', 'SIGKILL', 'SIGINT', 'SIGUSR1', 'SIGUSR2',
                     'SIGCHLD', 'SIGPIPE', 'SIGALRM', 'SIGSEGV', 'SIGSTOP']:
        sig = getattr(signal, sig_name, None)
        if sig is not None:
            print(f"    {sig_name:12s} = {sig.value:2d}")

    # Check for real-time signals (Linux only)
    if hasattr(signal, 'SIGRTMIN'):
        print(f"\n  Real-time signals available: SIGRTMIN({signal.SIGRTMIN})"
              f" to SIGRTMAX({signal.SIGRTMAX})")
    else:
        print("\n  Real-time signals: NOT available on this platform")

    # Check for signalfd
    print()
    if IS_LINUX:
        print("  signalfd: Available (import via ctypes or os module)")
        print("  Use signalfd + epoll for event-loop signal handling")
    elif IS_MACOS:
        print("  signalfd: NOT available on macOS")
        print("  Use kqueue with EVFILT_SIGNAL instead")
        print("  Or use the self-pipe trick: signal handler writes to a pipe,")
        print("  event loop monitors the pipe with kqueue/select")


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    """Run all signal demos."""
    print("=" * 72)
    print("  DAY 49: SIGNALS -- Kernel-to-Userspace Async Notifications")
    print("  Target: HFT / Systems Programming Interviews")
    print("=" * 72)

    if os.name == 'nt':
        print("\n  ERROR: This program requires a Unix-like OS (Linux or macOS).")
        print("  Windows has limited signal support.")
        sys.exit(1)

    # Check that we're running in the main thread (required for signal handling)
    if threading.current_thread() is not threading.main_thread():
        print("\n  ERROR: Signal demos must run in the main thread.")
        sys.exit(1)

    show_platform_info()

    demo_signal_handlers()
    demo_signal_masking()
    demo_sigchld_handling()
    demo_multithreaded_signals()
    demo_graceful_shutdown()
    demo_sigpipe_handling()

    # -----------------------------------------------------------------------
    # KEY TAKEAWAYS
    # -----------------------------------------------------------------------
    section_header("KEY TAKEAWAYS")

    print("""
    1. SIGNAL DELIVERY: Kernel sets pending bit, delivers on return to
       userspace. Handler runs on the process stack (or alt stack).

    2. ASYNC-SIGNAL-SAFETY: Only call safe functions from signal handlers.
       In practice: just set a volatile flag and return.
       Safe: write(), _exit(), signal()
       UNSAFE: printf(), malloc(), pthread_mutex_lock()

    3. SIGNAL MASKING: pthread_sigmask() controls which signals a thread
       accepts. Blocked signals stay pending until unblocked.

    4. MULTI-THREADED PROGRAMS: Block signals in ALL threads, handle in
       ONE dedicated thread via sigwait() or signalfd().

    5. SIGPIPE: ALWAYS ignore in network programs. Otherwise one dropped
       connection kills your entire trading system.

    6. GRACEFUL SHUTDOWN PATTERN:
       - Handler: set flag only (async-signal-safe)
       - Main loop: check flag, run cleanup sequence
       - Backstop: SIGALRM to force exit if cleanup hangs

    7. signalfd (LINUX): Convert signals to fd events for epoll integration.
       Eliminates async-signal-safety concerns entirely.
       On macOS: use kqueue EVFILT_SIGNAL or self-pipe trick.

    8. sigaction() OVER signal(): Always use sigaction() in production.
       SA_RESTART to handle interrupted syscalls. SA_SIGINFO for extra info.
    """)


if __name__ == "__main__":
    main()


# =============================================================================
# FURTHER READING
# =============================================================================
# - signal(7) — signal semantics, standard vs real-time signals, default
#   dispositions, and delivery ordering.
#   https://man7.org/linux/man-pages/man7/signal.7.html
# - signal-safety(7) — the list of async-signal-safe functions you may call
#   from a handler, and why most of libc is off-limits.
#   https://man7.org/linux/man-pages/man7/signal-safety.7.html
# - sigaction(2) — installing handlers, SA_RESTART, SA_SIGINFO, and the
#   siginfo_t passed to real-time signal handlers.
#   https://man7.org/linux/man-pages/man2/sigaction.2.html
# =============================================================================
