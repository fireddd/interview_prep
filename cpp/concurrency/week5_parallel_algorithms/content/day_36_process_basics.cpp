#include <atomic>
#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

#if defined(__unix__) || defined(__APPLE__)
#  include <sys/wait.h>   // waitpid, WIFEXITED, WEXITSTATUS
#  include <unistd.h>     // fork, execlp, getpid, _exit
#  define HAVE_POSIX_PROCESS 1
#else
#  define HAVE_POSIX_PROCESS 0
#endif

/*
Day 36: Processes vs Threads
============================

You already know a *thread*: `std::thread` runs a function alongside the rest of
your program, and all threads in a program share one pile of memory. A *process*
is the bigger box that contains those threads: it is one running instance of a
program, with its own private memory (its "address space"), its own file
descriptors, and its own process id (PID). Threads live inside a process.

The one fact that drives everything this week: **threads share memory, processes
do not.** Two threads that both hold a pointer to the same `int` see each
other's writes (which is exactly why we need mutexes and atomics). Two processes
each get their own copy of memory; a write in one is invisible to the other. To
talk, they must use an explicit channel -- a pipe, a socket, or a shared-memory
segment (that is Day 37).

How do you make a second process? On Unix (Linux, macOS) with `fork()`. `fork()`
is strange the first time you see it: it clones the calling process and returns
*twice* -- once in the parent (returning the child's PID) and once in the child
(returning 0). Both continue from the same line. The child is a near-exact copy,
including a copy of every variable. Modern kernels make this cheap with
*copy-on-write* (COW): parent and child initially share the same physical RAM
pages marked read-only, and the kernel only duplicates a page the moment either
side writes to it. So the copy is logical (each side has private memory) even
though the physical duplication is lazy.

To run a *different* program, the child calls one of the `exec*()` functions,
which replaces its memory image with a new executable (the `fork` + `exec` pair
is how a shell launches every command). The parent calls `waitpid()` to collect
the child's 8-bit exit status and reap it; a child that has exited but not yet
been waited-for is a *zombie* (it lingers in the process table until reaped).

`fork`/`exec`/`waitpid` are POSIX OS facilities and only exist on Unix, so we
guard them with `#if defined(__unix__) || defined(__APPLE__)` and print a
portable message elsewhere. The thread demo is standard C++ and runs everywhere.

What you will be able to do after this lesson:
    - State precisely what is shared between threads vs between processes.
    - Use fork/exec/waitpid and read a child's exit status.
    - Demonstrate that a child gets a *copy* of memory, not a shared view.
    - Explain copy-on-write and what a zombie process is and how to avoid one.

Interview checkpoints:
    - "Thread vs process at the OS level -- what is shared, what is not?"
    - "What is copy-on-write and how does fork() use it?"
    - "Walk the child lifecycle: fork, exec, wait, exit status. Avoiding zombies?"
*/

namespace curriculum {

// --- Demo 1: threads share the process's memory -------------------------------
// Four threads increment the SAME atomic counter. They see one another's writes
// because they share the one address space. Contrast with Demo 2.
void demo_threads_share_memory() {
    std::cout << "Demo 1: threads share memory (one address space)\n";
    std::atomic<int> shared_counter{0};   // one variable, visible to all threads
    std::vector<std::thread> threads;
    for (int t = 0; t < 4; ++t) {
        threads.emplace_back([&shared_counter] {
            for (int i = 0; i < 10000; ++i)
                shared_counter.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& th : threads) th.join();
    std::cout << "  4 threads x 10000 increments of a shared counter -> "
              << shared_counter.load() << " (expected 40000)\n"
              << "  Every thread saw the same variable, so the writes accumulated.\n";
}

#if HAVE_POSIX_PROCESS
// --- Demo 2: fork() gives the child a COPY of memory --------------------------
// The parent sets x=100, forks, and the child sets x=142 and exits with that
// value as its status. The parent then prints its OWN x -- still 100 -- proving
// the child mutated a private copy, not shared state.
void demo_fork_copies_memory() {
    std::cout << "Demo 2: fork() -> child gets a private COPY of memory\n";
    volatile int x = 100;   // volatile so the compiler can't fold the reads away
    std::cout << "  before fork: parent x=" << x << " (address " << (void*)&x << ")\n";
    std::cout.flush();   // flush parent's buffer BEFORE fork, else the child
                         // inherits a copy of the pending buffer and re-prints it

    pid_t pid = ::fork();
    if (pid < 0) {
        std::cout << "  fork() failed; skipping.\n";
        return;
    }
    if (pid == 0) {
        // ---- Child branch. Its x has the SAME address (COW) but is private. ----
        x = 142;
        // _exit (not exit/return) from a forked child: skip the parent's atexit
        // handlers and buffered-stream flushing that belong to the parent's copy.
        ::_exit(static_cast<int>(x) & 0xFF);   // exit status is only 8 bits
    }
    // ---- Parent branch: wait for the child and read its 8-bit exit status. ----
    int status = 0;
    ::waitpid(pid, &status, 0);
    int child_x = WIFEXITED(status) ? WEXITSTATUS(status) : -1;
    std::cout << "  child set x=142 and exited with status " << child_x << '\n';
    std::cout << "  after fork: parent x=" << x
              << " (UNCHANGED -- child mutated its own copy)\n";
}

// --- Demo 3: fork() + exec() runs a different program -------------------------
// The child replaces itself with /bin/echo. Its exit status (0 = success) is
// collected with waitpid. This fork+exec+wait triple is how a shell runs a
// command.
void demo_fork_exec() {
    std::cout << "Demo 3: fork() + exec() launches another program\n";
    std::cout.flush();   // flush before fork so the exec'd program's output
                         // (written straight to the fd) stays in order
    pid_t pid = ::fork();
    if (pid < 0) { std::cout << "  fork() failed; skipping.\n"; return; }
    if (pid == 0) {
        // Replace this child's image with /bin/echo. On success execlp never
        // returns; if it does return, exec failed.
        ::execlp("echo", "echo", "  [child] hello from an exec'd program", (char*)nullptr);
        ::_exit(127);   // 127 = "command not found", the shell's convention
    }
    int status = 0;
    ::waitpid(pid, &status, 0);   // reap the child -> no zombie
    std::cout << "  child (echo) exited with status "
              << (WIFEXITED(status) ? WEXITSTATUS(status) : -1)
              << " (0 = success)\n";
}
#else
void demo_fork_copies_memory() {
    std::cout << "Demo 2: fork() -> child gets a private COPY of memory\n";
    std::cout << "  [skipped] fork() is a POSIX facility; not available on this OS.\n";
}
void demo_fork_exec() {
    std::cout << "Demo 3: fork() + exec() launches another program\n";
    std::cout << "  [skipped] fork()/exec() are POSIX facilities; not on this OS.\n";
}
#endif

}  // namespace curriculum

int main() {
    std::cout << "Day 36: Processes vs Threads\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_threads_share_memory();
    std::cout << '\n';
    curriculum::demo_fork_copies_memory();
    std::cout << '\n';
    curriculum::demo_fork_exec();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A process is one running program with private memory; threads live\n"
        "     inside it and SHARE that memory. Threads share, processes do not.\n"
        "  2. fork() clones the caller and returns twice: child PID in the parent,\n"
        "     0 in the child. The child gets a private COPY of all memory.\n"
        "  3. Copy-on-write makes fork cheap: pages are shared read-only and only\n"
        "     duplicated when one side writes. The copy is logical, not eager.\n"
        "  4. exec*() replaces the child's image with a new program; fork+exec is\n"
        "     how shells launch commands. Exit status is only 8 bits (0..255).\n"
        "  5. waitpid() reaps the child and reads its status. An exited-but-not-\n"
        "     yet-waited child is a ZOMBIE; always wait to avoid leaking them.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - man7 fork(2) — how a process clones itself: return value in parent vs
//   child, copy-on-write address space, and PID semantics —
//   https://man7.org/linux/man-pages/man2/fork.2.html
// - man7 exec(3) — replacing a process image with a new program, the other
//   half of the fork+exec idiom —
//   https://man7.org/linux/man-pages/man3/exec.3.html
// =============================================================================
