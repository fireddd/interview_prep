#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Exercise - Day 36: Processes vs Threads
=======================================

Problem: implement two small functions that expose the core difference between
threads (shared memory) and processes (copied memory). No POSIX required -- we
MODEL the process copy semantics with plain values so the test is portable and
deterministic.

    1. shared_counter_total(num_threads, per_thread)
         Launch `num_threads` std::thread workers. Each does `per_thread`
         increments of ONE shared std::atomic<int>. Join all, return the final
         value. Because threads share memory, the result must be
         num_threads * per_thread.

    2. child_after_fork(parent_value)
         MODEL fork(): the "child" receives a COPY of parent_value, adds 42 to
         its own copy, and returns that copy. The parent's original value is
         untouched (the caller still holds it). Return the child's copy.
         This mirrors Day 36 Demo 2 without needing a real fork().

Fill in every TODO(you). The tests() harness fails (assertion) until correct.

Quiz:
Q1: At the OS level, what is shared between two threads and what is NOT shared
    between two processes?
A1: Threads in one process share the address space (memory), file descriptors,
    and PID. Two processes each have a private address space; a write in one is
    invisible to the other unless they use explicit IPC.

Q2: fork() returns twice. What value comes back in the parent, and in the child?
A2: In the parent it returns the child's PID (> 0); in the child it returns 0.
    (< 0 means the fork failed.)

Q3: What is copy-on-write, and why does it make fork() cheap?
A3: After fork, parent and child share the same physical pages marked read-only;
    the kernel duplicates a page only when one side writes to it. So a logically
    private copy is made lazily instead of eagerly copying all of memory.

Q4: What is a zombie process and how do you avoid one?
A4: A child that has exited but whose exit status has not been collected; it
    lingers in the process table. Avoid it by calling wait()/waitpid() (or
    reaping via SIGCHLD) so the child is reaped.
*/

namespace curriculum {

// TODO(you): launch num_threads threads, each incrementing a single shared
// atomic `per_thread` times; join them; return the final total.
int shared_counter_total(int num_threads, int per_thread) {
    (void)num_threads;
    (void)per_thread;
    return -1;  // TODO(you): replace with the real implementation
}

// TODO(you): model a forked child. Receive parent_value BY VALUE (a copy),
// mutate the copy (+42), and return it. The caller's original is unaffected.
int child_after_fork(int parent_value) {
    (void)parent_value;
    return -1;  // TODO(you): replace with the real implementation
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1. Threads share memory: every increment lands on the same counter.
    assert(shared_counter_total(4, 10000) == 40000);
    assert(shared_counter_total(1, 5) == 5);
    assert(shared_counter_total(8, 0) == 0);

    // 2. The "child" mutates only its own copy; the parent's value is intact.
    int parent_value = 100;
    int child_value = child_after_fork(parent_value);
    assert(child_value == 142);
    assert(parent_value == 100);  // parent's copy unchanged -> not shared
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
