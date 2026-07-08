#include <condition_variable>
#include <iostream>
#include <mutex>
#include <queue>
#include <string>
#include <thread>

// POSIX process + IPC facilities. Guarded so the file still compiles on
// non-POSIX platforms (see the #else fallback in demo_processes_and_pipe_ipc).
#if defined(__unix__) || defined(__APPLE__)
  #include <cstddef>      // size_t
  #include <cstdio>       // std::perror
  #include <sys/wait.h>   // waitpid, WIFEXITED, WEXITSTATUS
  #include <unistd.h>     // pipe, fork, read, write, close, _exit, getpid
  #define CURRICULUM_HAVE_POSIX 1
#else
  #define CURRICULUM_HAVE_POSIX 0
#endif

/*
Day 23: Processes and IPC (Inter-Process Communication)
=======================================================

You already know a THREAD: an independent flow of execution. What you may not
have internalized is *where* a thread lives. Every thread inside one program
shares one ADDRESS SPACE -- the same heap, the same globals, the same pointers
mean the same bytes. That is why threads communicate almost for free (write a
variable here, read it there) and also why one buggy thread can corrupt the
whole program: a stray write through a bad pointer, or a `delete`d object used
by another thread, damages memory that *every* thread depends on. There is no
wall between threads.

A PROCESS is the wall. A process is a running program with its own private
address space, handed to it by the operating system (OS). Two processes cannot
see each other's memory at all -- if process A scribbles through a bad pointer,
process B is untouched, because B's pages are simply not mapped into A. The OS
boundary is a hardware-enforced safety guarantee (the memory management unit
refuses the access). The price: two processes cannot just share a variable; to
communicate they must go THROUGH the OS. That is what "IPC" -- inter-process
communication -- means: the deliberate channels the kernel gives you to move
data across the wall.

The trading-systems angle (why this is an interview topic): a serious market
system runs the market-data receiver in one process and the strategy engine in
another *on purpose*. A memory-corruption bug or crash in the data decoder must
NOT be able to reach into the strategy's order state and fire a garbage order.
Isolation is bought with a process boundary; the two halves then talk over an
explicit IPC channel (a pipe, a shared-memory ring, a socket). You trade a
little communication cost for a fault-containment guarantee.

Creating a process: fork() and exec(). `fork()` clones the calling process. The
child is a near-exact COPY of the parent -- same code, same open files, and a
copy of all the memory. Modern kernels make that copy cheap with COPY-ON-WRITE
(COW): parent and child initially share the same physical pages marked
read-only, and only when one side *writes* a page does the kernel duplicate just
that one page. So the child sees the parent's values, but its later changes are
private -- isolation. `exec()` then optionally replaces the child's memory image
with a brand-new program. The classic pattern is fork-then-exec.

The multithreaded fork hazard (interviewers love this): fork() copies only the
CALLING thread. If another thread held a mutex at the instant of fork, the child
inherits that mutex in the LOCKED state with no thread alive to ever unlock it
-> the child deadlocks the moment it touches that lock (this includes locks
buried inside malloc and stdio). The discipline: between fork() and exec() a
multithreaded program must call only ASYNC-SIGNAL-SAFE functions -- essentially
just set up file descriptors and exec. Do not allocate, do not printf, do not
lock. "fork-then-exec only" is the rule this hazard produces.

What you will be able to do after this lesson:
    - Explain, precisely, what a thread shares vs what a process isolates.
    - Use REAL fork() + pipe() + waitpid() to pass a message between processes.
    - State what fork copies (a COW snapshot) vs what it shares (open fds).
    - Explain why holding a lock across fork() in a threaded program deadlocks.
    - Choose between pipe, shared memory, and message passing for a given need.

Interview checkpoints:
    - "Thread vs process: what's the isolation guarantee, and who enforces it?"
    - "After fork(), the child changes a variable. Does the parent see it? Why?"
    - "Your multithreaded server deadlocks in the child after fork(). Why?"
    - "Pipe vs shared memory vs message passing -- when would you pick each?"
*/

namespace curriculum {

// --- Demo 1: threads SHARE one address space (real, portable) ------------------
// A plain int on the parent thread's stack; a spawned thread writes to it by
// reference. The parent sees the write because both threads address the SAME
// bytes. This is the thing a process boundary would NOT allow.
void demo_thread_shares_memory() {
    std::cout << "Demo 1: threads share the parent's address space\n";
    int shared_value = 100;
    std::cout << "  before: parent sees shared_value = " << shared_value << "\n";

    std::thread worker([&shared_value] {
        // Same address as the parent's variable -> the parent will observe this.
        shared_value = 999;
    });
    worker.join();  // join creates a happens-before edge: the write is visible.

    std::cout << "  after : parent sees shared_value = " << shared_value
              << "  <- the thread's write reached the parent (shared memory)\n";
    std::cout << "  Contrast this with Demo 2, where a *process* changing its\n"
                 "  copy leaves the parent's copy untouched.\n";
}

#if CURRICULUM_HAVE_POSIX

// --- Demo 2 (REAL IPC): fork() + pipe() + waitpid() ----------------------------
// A pipe() is a one-directional kernel-buffered byte stream. It returns two file
// descriptors (small ints naming an OS resource): fds[0] is the READ end, fds[1]
// is the WRITE end. After fork(), BOTH processes hold copies of both fds (open
// file descriptors are one of the things fork carries across). Each side closes
// the end it does not use, then the child writes a message and the parent reads
// it -- real data crossing the process wall through the OS.
void demo_processes_and_pipe_ipc() {
    std::cout << "Demo 2 (REAL IPC): fork() + pipe() + waitpid() on POSIX\n";

    int fds[2];
    if (::pipe(fds) == -1) {           // fds[0]=read end, fds[1]=write end
        std::perror("  pipe");
        return;
    }
    const int read_end = fds[0];
    const int write_end = fds[1];

    // A variable in the PARENT. After fork the child gets a copy-on-write copy.
    int parent_value = 100;

    std::cout.flush();                 // flush our stdio buffer BEFORE fork so
                                       // the child cannot inherit & re-emit it.

    const pid_t pid = ::fork();
    if (pid == -1) {
        std::perror("  fork");
        ::close(read_end);
        ::close(write_end);
        return;
    }

    if (pid == 0) {
        // ---- CHILD: has its OWN address space (a COW copy of the parent's) ----
        ::close(read_end);             // child only writes; close the read end.

        parent_value = 999;            // writes the child's PRIVATE copy (COW).
        const std::string msg =
            "hello parent, I am the child (pid " + std::to_string(::getpid()) +
            "); I set my copy of parent_value to " + std::to_string(parent_value);

        const char* p = msg.data();
        size_t remaining = msg.size();
        while (remaining > 0) {        // write() may transfer fewer bytes; loop.
            const ssize_t w = ::write(write_end, p, remaining);
            if (w <= 0) break;
            p += w;
            remaining -= static_cast<size_t>(w);
        }
        ::close(write_end);            // closing the write end signals EOF.

        // _exit (not exit/return): skip flushing stdio buffers we inherited, and
        // return exit status 42 for the parent's waitpid() to read.
        ::_exit(42);
    }

    // ---- PARENT: continues with its OWN, unchanged copy of parent_value -------
    ::close(write_end);                // parent only reads; close the write end.

    std::string received;
    char buf[256];
    ssize_t n;
    while ((n = ::read(read_end, buf, sizeof(buf))) > 0) {
        received.append(buf, static_cast<size_t>(n));  // read until EOF (n==0)
    }
    ::close(read_end);

    int status = 0;
    ::waitpid(pid, &status, 0);        // reap the child; harvest its exit status.

    std::cout << "  parent received over the pipe: \"" << received << "\"\n";
    if (WIFEXITED(status)) {
        std::cout << "  child exited normally with status "
                  << WEXITSTATUS(status) << " (we sent 42)\n";
    } else {
        std::cout << "  child terminated abnormally\n";
    }
    std::cout << "  ISOLATION PROOF: parent's parent_value is still "
              << parent_value
              << " -- the child changed only its private copy (copy-on-write).\n";
}

#else  // ---- non-POSIX fallback: SIMULATED message passing, not real IPC -------

// fork()/pipe() are POSIX-only. On other platforms we cannot demonstrate real
// process IPC, so we demonstrate the SAME message-passing CONCEPT in-process:
// one thread writes into a synchronized queue, another reads it out. This is
// NOT process isolation -- both threads share this one address space -- but it
// teaches the "send a message, receive a copy" shape that real IPC provides.
void demo_processes_and_pipe_ipc() {
    std::cout << "Demo 2 (SIMULATED): fork()/pipe() are POSIX-only on this "
                 "platform.\n"
                 "  Showing the message-passing CONCEPT in-process instead "
                 "(NOT real isolation).\n";

    std::mutex mu;
    std::condition_variable cv;
    std::queue<std::string> channel;
    bool closed = false;

    std::thread producer([&] {
        {
            std::lock_guard<std::mutex> lock(mu);
            channel.push("hello consumer, this is a simulated in-process message");
            closed = true;
        }
        cv.notify_one();
    });

    std::string received;
    {
        std::unique_lock<std::mutex> lock(mu);
        cv.wait(lock, [&] { return closed || !channel.empty(); });
        received = channel.front();
        channel.pop();
    }
    producer.join();

    std::cout << "  consumer received: \"" << received << "\"\n";
    std::cout << "  (Real IPC would copy this across a PROCESS boundary; here "
                 "both ends share one address space.)\n";
}

#endif  // CURRICULUM_HAVE_POSIX

// --- Demo 3: comparing the three IPC mechanisms (prose the code above earns) ---
// The pipe in Demo 2 is one concrete choice. An interview will ask you to place
// it against the alternatives. This demo prints the trade-off table; the real
// pipe you just ran is the "PIPE" row made concrete.
void demo_ipc_mechanism_tradeoffs() {
    std::cout << "Demo 3: choosing an IPC mechanism\n";
    std::cout <<
        "  PIPE            : a kernel-buffered byte stream. Simplest to use;\n"
        "                    the kernel copies bytes in and out (one copy each\n"
        "                    way). Great for a request/response or log stream.\n"
        "                    This is exactly what Demo 2 used.\n"
        "  SHARED MEMORY   : both processes map the SAME physical pages, so data\n"
        "                    moves with NO copy -- the fastest option, the basis\n"
        "                    of low-latency ring buffers. But the kernel gives\n"
        "                    you no synchronization: you must add your own\n"
        "                    (a semaphore/futex, or lock-free atomics in the\n"
        "                    shared region), and getting that wrong is a race or\n"
        "                    a torn read. Power with a loaded footgun.\n"
        "  MESSAGE PASSING : send a COPY of the data; no shared mutable state.\n"
        "                    You pay a copy but eliminate shared-state races by\n"
        "                    construction. Across a process boundary this is\n"
        "                    often DELIBERATELY preferred over a clever shared\n"
        "                    lock-free structure: simpler, isolated, and a fault\n"
        "                    on one side cannot corrupt the other's state.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 23: Processes and IPC\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_thread_shares_memory();
    std::cout << '\n';
    curriculum::demo_processes_and_pipe_ipc();
    std::cout << '\n';
    curriculum::demo_ipc_mechanism_tradeoffs();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Threads share ONE address space (cheap communication, but one\n"
        "     thread's memory bug corrupts the whole process). A process has its\n"
        "     OWN address space; the OS-enforced boundary is the isolation.\n"
        "  2. fork() makes the child a copy-on-write SNAPSHOT of the parent: the\n"
        "     child sees inherited values but its writes are private (Demo 2\n"
        "     proved the parent's value stayed unchanged). Open file descriptors\n"
        "     are carried across; memory is copied.\n"
        "  3. A pipe() gives a read end and a write end; after fork() each side\n"
        "     closes the end it doesn't use, then bytes flow through the kernel.\n"
        "     waitpid() reaps the child and delivers its exit status.\n"
        "  4. Holding a mutex across fork() in a multithreaded program leaves the\n"
        "     child with a permanently-locked mutex and no thread to unlock it\n"
        "     -> deadlock. Between fork() and exec(), call only async-signal-safe\n"
        "     functions (the fork-then-exec-only discipline).\n"
        "  5. IPC choice: PIPE (simple, kernel-copied byte stream), SHARED MEMORY\n"
        "     (no copy, fastest, but YOU supply the synchronization), MESSAGE\n"
        "     PASSING (a copy buys you no-shared-state isolation -- often the\n"
        "     right call across a process boundary).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - man7.org: fork(2) -- exactly what a child inherits (memory copy-on-write,
//   fds, etc.) and the "returns twice" semantics this lesson demonstrates
//   https://man7.org/linux/man-pages/man2/fork.2.html
// - man7.org: pipe(2) -- the anonymous unidirectional byte channel used here
//   for parent<->child IPC, including its read/write and EOF behavior
//   https://man7.org/linux/man-pages/man2/pipe.2.html
// - Beej's Guide to Unix IPC -- a friendly tour of pipes, FIFOs, shared memory,
//   message queues, and semaphores with runnable examples
//   https://beej.us/guide/bgipc/
// =============================================================================
