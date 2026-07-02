#!/usr/bin/env python3
"""
Exercise -- Day 49: Signals
=============================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_49.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: A long-running network server does not set SIG_IGN for SIGPIPE.
    A client disconnects mid-write.  What happens by default?

    A) The write() call returns -1 with errno EPIPE and the server continues
    B) The kernel silently drops the data and the server continues
    C) The process is terminated by the default SIGPIPE handler
    D) The connection is reset and the kernel retries the write

Q2: Why are signals problematic in multi-threaded programs?

    A) Signals are always delivered to the main thread only
    B) A process-directed signal is delivered to an arbitrary thread
       whose signal mask does not block it, making behavior unpredictable
    C) Each thread has its own signal disposition table
    D) Signals cannot be sent to multi-threaded processes at all

Q3: printf() and malloc() must not be called inside a signal handler.
    What is the correct term for functions that ARE safe to call?

    A) Thread-safe functions
    B) Reentrant functions
    C) Async-signal-safe functions (POSIX-defined subset: write, _exit, etc.)
    D) Lock-free functions

Q4: What is the key advantage of sigaction() over signal()?

    A) sigaction() is faster because it avoids a syscall
    B) sigaction() provides reliable semantics: the handler is not reset,
       SA_RESTART can auto-restart interrupted syscalls, and SA_SIGINFO
       provides extra context
    C) signal() is deprecated and no longer available on modern systems
    D) sigaction() allows catching SIGKILL and SIGSTOP

Q5: A process blocks SIGUSR1 using sigprocmask, then another process
    sends SIGUSR1 five times.  When the signal is unblocked, how many
    times is the handler invoked?

    A) Five times -- one per signal sent
    B) Exactly once -- standard (non-real-time) signals do not queue;
       a pending bit is set, not a counter
    C) Zero times -- blocked signals are discarded
    D) It depends on the OS scheduler's timing

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  The default disposition for SIGPIPE is process termination.
        Network servers MUST ignore SIGPIPE (signal(SIGPIPE, SIG_IGN))
        or a single dropped client connection kills the entire server.
        After ignoring, write() returns -1/EPIPE which can be handled.

Q2 = B  A process-directed signal (e.g. from kill()) is delivered to any
        thread whose mask does not block it.  The standard pattern is to
        block all signals in worker threads and dedicate one thread to
        signal handling (via sigwait or signalfd).

Q3 = C  Async-signal-safe functions are the POSIX-defined set that is
        safe to call from a signal handler.  printf uses stdio locks and
        malloc uses heap locks -- if the signal interrupts code already
        holding those locks, calling them from the handler deadlocks.
        Safe functions include write(), _exit(), signal(), and ~30 others.

Q4 = B  signal() has unreliable semantics on some systems: the handler
        may be reset to SIG_DFL after delivery (System V behavior).
        sigaction() guarantees the handler stays installed, supports
        SA_RESTART to avoid EINTR pain, and SA_SIGINFO to receive
        siginfo_t with sender PID, fault address, etc.

Q5 = B  Standard Unix signals use a single pending bit per signal number.
        Sending SIGUSR1 five times while it is blocked sets the pending
        bit once.  When unblocked, the handler fires exactly once.
        POSIX real-time signals (SIGRTMIN..SIGRTMAX) do queue.
"""

import os
import sys
import signal
import time
import struct
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =====================================================================
# EXERCISE 1: Signal Handler Demo
# =====================================================================

def exercise_1_signal_handler_demo():
    """
    Install signal handlers for SIGUSR1 and SIGUSR2, then fork a child
    process that sends those signals to the parent.

    Steps:
        1. Install a handler for SIGUSR1 that prints "Received SIGUSR1"
           using os.write (async-signal-safe) -- NOT print().
        2. Install a handler for SIGUSR2 that prints "Received SIGUSR2".
        3. Fork a child process.
        4. In the child: sleep briefly, send SIGUSR1 to parent, sleep,
           send SIGUSR2 to parent, then exit.
        5. In the parent: wait for the child (os.waitpid) and report
           which signals were received and in what order.

    Track received signals in a list (append is safe in CPython due to
    GIL; in C use volatile sig_atomic_t).
    """
    pass


# =====================================================================
# EXERCISE 2: Signal Masking Demo
# =====================================================================

def exercise_2_signal_masking():
    """
    Demonstrate signal blocking/pending/unblocking behavior.

    Steps:
        1. Block SIGUSR1 using signal.pthread_sigmask(signal.SIG_BLOCK, ...).
        2. Send SIGUSR1 to yourself (os.kill(os.getpid(), signal.SIGUSR1)).
        3. Check that SIGUSR1 is pending using signal.sigpending().
        4. Install a handler for SIGUSR1 that records delivery time.
        5. Unblock SIGUSR1 using signal.pthread_sigmask(signal.SIG_UNBLOCK, ...).
        6. Verify the handler fired and print the time between send and delivery.

    Bonus: send SIGUSR1 three times while blocked, then unblock and
    verify the handler fires only ONCE (standard signals don't queue).
    """
    pass


# =====================================================================
# EXERCISE 3: Graceful Shutdown Simulator
# =====================================================================

def exercise_3_graceful_shutdown():
    """
    Implement the canonical graceful-shutdown pattern used in production
    servers and HFT systems.

    Pattern:
        1. Install a SIGTERM handler that sets a global flag (do NOT do
           cleanup inside the handler -- only set the flag).
        2. Install a SIGALRM handler as a backstop: if the process has
           not exited within N seconds of receiving SIGTERM, SIGALRM
           fires and forces _exit(1).
        3. Run a simulated main loop that checks the shutdown flag each
           iteration.  Each iteration does fake "work" (sleep 0.1s).
        4. When the flag is set, the main loop breaks, runs cleanup
           (close files, flush logs, etc.), then exits normally.
        5. Fork a child that sends SIGTERM to the parent after a short
           delay so the demo runs automatically.

    Print timestamps at each stage.  This pattern is used in every
    well-written daemon and in HFT gateways that drain in-flight orders.
    """
    pass


# =====================================================================
# EXERCISE 4: SIGPIPE Safety Demo
# =====================================================================

def exercise_4_sigpipe_safety():
    """
    Demonstrate why ignoring SIGPIPE is critical for network programs.

    Steps:
        1. Create a pipe with os.pipe(), close the READ end (broken pipe).
        2. WITHOUT ignoring SIGPIPE: fork a child that writes to the
           broken pipe.  Observe it is killed (signal 13 = SIGPIPE).
        3. WITH SIGPIPE ignored: fork another child that ignores SIGPIPE
           first, writes to broken pipe.  Observe BrokenPipeError but
           the process SURVIVES.
        4. Print exit status of each child to show the difference.

    HFT: a market data distributor must not die because one consumer
    disconnects.
    """
    pass


# =====================================================================
# EXERCISE 5: Signal Info Display
# =====================================================================

def exercise_5_signal_info():
    """
    Build a reference table of all signals on the current platform.

    For each signal number 1..64 (or up to NSIG):
        1. Look up the signal name (signal.Signals(signum).name).
        2. Determine default action (Term, Core, Stop, Ign, Cont).
        3. Mark whether catchable (SIGKILL=9 and SIGSTOP=19 cannot).
        4. Note HFT relevance (SIGPIPE, SIGTERM, SIGSEGV, SIGCHLD...).

    Print a formatted table: Number | Name | Default | Catchable | Notes
    Handle platform differences (some signals exist only on Linux).
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_signal_handler_demo():
    """Signal handler demo with SIGUSR1/SIGUSR2 and fork."""
    received = []

    def handle_usr1(signum, frame):
        os.write(sys.stdout.fileno(), b"  [handler] Received SIGUSR1\n")
        received.append("SIGUSR1")

    def handle_usr2(signum, frame):
        os.write(sys.stdout.fileno(), b"  [handler] Received SIGUSR2\n")
        received.append("SIGUSR2")

    signal.signal(signal.SIGUSR1, handle_usr1)
    signal.signal(signal.SIGUSR2, handle_usr2)

    parent_pid = os.getpid()
    pid = os.fork()
    if pid == 0:
        time.sleep(0.05)
        os.kill(parent_pid, signal.SIGUSR1)
        time.sleep(0.05)
        os.kill(parent_pid, signal.SIGUSR2)
        time.sleep(0.05)
        os.kill(parent_pid, signal.SIGUSR1)
        os._exit(0)
    else:
        os.waitpid(pid, 0)
        time.sleep(0.05)
        print(f"  Signals received in order: {received}")
        print(f"  Total signals: {len(received)}")
        signal.signal(signal.SIGUSR1, signal.SIG_DFL)
        signal.signal(signal.SIGUSR2, signal.SIG_DFL)


def solution_2_signal_masking():
    """Demonstrate signal blocking, pending, and delivery."""
    delivery_time = [None]
    delivery_count = [0]

    def handler(signum, frame):
        delivery_time[0] = time.monotonic()
        delivery_count[0] += 1
        os.write(sys.stdout.fileno(), b"  [handler] SIGUSR1 delivered\n")

    signal.signal(signal.SIGUSR1, handler)

    # Step 1: Block SIGUSR1
    old_mask = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGUSR1})
    print("  SIGUSR1 blocked")

    # Step 2: Send SIGUSR1 three times while blocked
    send_time = time.monotonic()
    for i in range(3):
        os.kill(os.getpid(), signal.SIGUSR1)
        print(f"  Sent SIGUSR1 (attempt {i + 1})")

    # Step 3: Check pending signals
    pending = signal.sigpending()
    sigusr1_pending = signal.SIGUSR1 in pending
    print(f"  SIGUSR1 is pending: {sigusr1_pending}")

    # Step 4: Unblock SIGUSR1
    time.sleep(0.01)
    print("  Unblocking SIGUSR1...")
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGUSR1})
    time.sleep(0.01)

    # Step 5: Report
    if delivery_time[0] is not None:
        delay_us = (delivery_time[0] - send_time) * 1_000_000
        print(f"  Delivery delay: {delay_us:.0f} us")
    print(f"  Handler invocation count: {delivery_count[0]}")
    print(f"  Sent 3 times, delivered {delivery_count[0]} time(s)")
    print(f"  Standard signals do NOT queue -- only one delivery!")

    # Restore
    signal.signal(signal.SIGUSR1, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_SETMASK, old_mask)


def solution_3_graceful_shutdown():
    """Graceful shutdown with flag pattern, SIGTERM + SIGALRM backstop."""
    shutdown_flag = [False]
    t0 = time.monotonic()
    ts = lambda: f"{(time.monotonic() - t0) * 1000:.1f}ms"

    def sigterm_handler(signum, frame):
        os.write(sys.stdout.fileno(),
                 f"  [{ts()}] SIGTERM received -- setting flag\n".encode())
        shutdown_flag[0] = True
        signal.alarm(2)  # backstop

    def sigalrm_handler(signum, frame):
        os.write(sys.stdout.fileno(),
                 f"  [{ts()}] SIGALRM backstop -- forcing exit!\n".encode())
        os._exit(1)

    signal.signal(signal.SIGTERM, sigterm_handler)
    signal.signal(signal.SIGALRM, sigalrm_handler)

    parent_pid = os.getpid()
    pid = os.fork()
    if pid == 0:
        time.sleep(0.25)
        os.kill(parent_pid, signal.SIGTERM)
        os._exit(0)
    else:
        iteration = 0
        print(f"  [{ts()}] Main loop starting (PID {parent_pid})")
        while not shutdown_flag[0]:
            iteration += 1
            time.sleep(0.05)
        print(f"  [{ts()}] Detected shutdown after {iteration} iterations")
        print(f"  [{ts()}] Cleanup: flushing buffers...")
        time.sleep(0.05)
        print(f"  [{ts()}] Cleanup: closing connections...")
        time.sleep(0.05)
        print(f"  [{ts()}] Cleanup complete")
        signal.alarm(0)
        os.waitpid(pid, 0)
        print(f"  [{ts()}] Graceful exit")
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        signal.signal(signal.SIGALRM, signal.SIG_DFL)


def solution_4_sigpipe_safety():
    """Show SIGPIPE kills the process unless ignored."""

    # --- Case 1: SIGPIPE NOT ignored ---
    r_fd, w_fd = os.pipe()
    os.close(r_fd)  # break the pipe

    pid1 = os.fork()
    if pid1 == 0:
        # Child: default SIGPIPE disposition -- will be killed
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)
        try:
            os.write(w_fd, b"data to broken pipe")
        except OSError:
            pass
        os._exit(0)  # should not reach here
    else:
        _, status1 = os.waitpid(pid1, 0)
        os.close(w_fd)

        if os.WIFSIGNALED(status1):
            sig = os.WTERMSIG(status1)
            print(f"  Case 1 (no SIG_IGN): child killed by signal {sig} "
                  f"({signal.Signals(sig).name})")
        else:
            print(f"  Case 1: child exited with status {os.WEXITSTATUS(status1)}")

    # --- Case 2: SIGPIPE ignored ---
    r_fd2, w_fd2 = os.pipe()
    os.close(r_fd2)  # break the pipe

    pid2 = os.fork()
    if pid2 == 0:
        # Child: ignore SIGPIPE first
        signal.signal(signal.SIGPIPE, signal.SIG_IGN)
        try:
            os.write(w_fd2, b"data to broken pipe")
            os._exit(99)  # should not get here without error
        except BrokenPipeError:
            os.write(sys.stdout.fileno(),
                     b"  Case 2 (SIG_IGN): write() raised BrokenPipeError "
                     b"-- process SURVIVED\n")
            os._exit(0)
        except OSError as e:
            os.write(sys.stdout.fileno(),
                     f"  Case 2 (SIG_IGN): write() raised {e} -- process SURVIVED\n"
                     .encode())
            os._exit(0)
    else:
        _, status2 = os.waitpid(pid2, 0)
        os.close(w_fd2)

        if os.WIFSIGNALED(status2):
            sig = os.WTERMSIG(status2)
            print(f"  Case 2: child killed by signal {sig} (unexpected!)")
        else:
            exit_code = os.WEXITSTATUS(status2)
            print(f"  Case 2: child exited normally with code {exit_code}")

    print()
    print("  Lesson: ALWAYS ignore SIGPIPE in network servers.")
    print("  signal(SIGPIPE, SIG_IGN) + handle EPIPE/BrokenPipeError in code.")


def solution_5_signal_info():
    """Display signal table with default actions and catchability."""

    default_actions = {
        "SIGHUP": "Term", "SIGINT": "Term", "SIGQUIT": "Core",
        "SIGILL": "Core", "SIGTRAP": "Core", "SIGABRT": "Core",
        "SIGBUS": "Core", "SIGFPE": "Core", "SIGKILL": "Term",
        "SIGUSR1": "Term", "SIGSEGV": "Core", "SIGUSR2": "Term",
        "SIGPIPE": "Term", "SIGALRM": "Term", "SIGTERM": "Term",
        "SIGCHLD": "Ign", "SIGCONT": "Cont", "SIGSTOP": "Stop",
        "SIGTSTP": "Stop", "SIGTTIN": "Stop", "SIGTTOU": "Stop",
        "SIGURG": "Ign", "SIGXCPU": "Core", "SIGXFSZ": "Core",
        "SIGVTALRM": "Term", "SIGPROF": "Term", "SIGWINCH": "Ign",
        "SIGIO": "Term", "SIGSYS": "Core",
    }
    hft_notes = {
        "SIGPIPE": "MUST ignore in network code",
        "SIGTERM": "Graceful shutdown trigger",
        "SIGINT": "Ctrl-C -- graceful shutdown",
        "SIGSEGV": "Segfault -- memory bug",
        "SIGBUS": "Bad alignment / mmap fault",
        "SIGCHLD": "Reap children, prevent zombies",
        "SIGUSR1": "App-defined (reload config)",
        "SIGUSR2": "App-defined (toggle debug)",
        "SIGKILL": "Uncatchable -- last resort",
        "SIGSTOP": "Uncatchable -- pause process",
        "SIGALRM": "Watchdog / backstop timer",
        "SIGABRT": "abort() -- core dump",
    }

    uncatchable = {signal.SIGKILL, signal.SIGSTOP}

    print(f"  {'Num':<5} {'Name':<12} {'Default':<8} {'Catch?':<7} {'Notes'}")
    print(f"  {'-' * 70}")

    for signum in range(1, 65):
        try:
            sig = signal.Signals(signum)
            name = sig.name
        except (ValueError, AttributeError):
            continue

        action = default_actions.get(name, "?")
        catchable = "No" if signum in uncatchable else "Yes"
        notes = hft_notes.get(name, "")

        print(f"  {signum:<5} {name:<12} {action:<8} {catchable:<7} {notes}")

    print(f"\n  Only SIGKILL(9) and SIGSTOP(19) cannot be caught.")
    print(f"  Key HFT: SIGPIPE(ignore), SIGTERM(shutdown), SIGALRM(watchdog)")


# =====================================================================

if __name__ == "__main__":
    print("=" * 70)
    print("Day 49: Signals")
    print("=" * 70)

    print("\n--- Solution 1: Signal Handler Demo ---\n")
    solution_1_signal_handler_demo()

    print("\n--- Solution 2: Signal Masking Demo ---\n")
    solution_2_signal_masking()

    print("\n--- Solution 3: Graceful Shutdown Simulator ---\n")
    solution_3_graceful_shutdown()

    print("\n--- Solution 4: SIGPIPE Safety Demo ---\n")
    solution_4_sigpipe_safety()

    print("\n--- Solution 5: Signal Info Display ---\n")
    solution_5_signal_info()

    print("\n" + "=" * 70)
    print("DAY 49 COMPLETE: Signals")
    print("=" * 70)
    print("""
Key Takeaways for HFT Interviews:
1. SIGPIPE: ALWAYS ignore in network servers. Handle EPIPE in code.
2. Async-signal-safe: only write/_exit/signal safe in handlers. No printf/malloc.
3. Use sigaction() not signal() -- reliable, SA_RESTART, SA_SIGINFO.
4. Graceful shutdown: handler sets flag, main loop checks, SIGALRM backstop.
5. Standard signals don't queue -- pending bit only. RT signals do queue.
6. Multi-threaded: block signals in workers, one thread handles via sigwait.
""")
