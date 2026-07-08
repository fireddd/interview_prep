#include <atomic>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 1: Concurrency Fundamentals
===============================

You already write correct single-threaded C++ for LeetCode. This week is about
what breaks the moment two threads touch the same memory, and the vocabulary an
interviewer expects you to use precisely. Start with two words people constantly
confuse:

  - CONCURRENCY is a structuring property: a program is concurrent if it has
    multiple independent tasks *in progress* over the same period. They may or
    may not run at literally the same instant. A single CPU core can be
    concurrent by rapidly switching between tasks (time-slicing).
  - PARALLELISM is an execution property: two tasks run at the *same instant* on
    two different hardware execution units (cores). Parallelism requires
    concurrency; concurrency does not require parallelism.

Why threads at all? A THREAD is the unit the OS schedules onto a core. A PROCESS
owns an address space (its memory) plus resources (file descriptors, etc.); the
threads *inside* one process all share that address space -- the same heap, the
same globals. That shared memory is exactly why threads are cheap to communicate
through (just read/write a variable, no copying) and exactly why they are
dangerous: two threads writing the same variable with no coordination is a DATA
RACE, and in C++ a data race is Undefined Behavior (UB) -- not "you get a
slightly wrong number", but "the standard makes no promise about your program at
all". The compiler is allowed to assume races never happen, so it may reorder or
cache your writes in registers, and the result can be worse than merely lower.

The C++ angle that interviewers love: `std::thread` maps to a real OS thread and
gives you TRUE parallelism across cores. This is unlike CPython, whose Global
Interpreter Lock (GIL) serializes bytecode so only one Python thread runs Python
code at a time -- CPython threads give concurrency but not CPU parallelism. In
C++ you get the parallelism *and* the full responsibility for synchronization.

What you will be able to do after this lesson:
    - State concurrency vs parallelism and processes vs threads precisely.
    - Reproduce a data race on a shared counter and read the wrong result.
    - Explain why `++counter` is not atomic (load / modify / store).
    - Launch std::threads and join them; explain what join() guarantees.

Interview checkpoints:
    - "Concurrency vs parallelism -- why does std::thread give true parallelism
       but CPython threads don't?"
    - "Show a concrete interleaving on a shared counter; why is the C++ result
       UB, not just wrong?"
    - "What's shared between threads of one process, and what isn't?"
*/


namespace curriculum {

// --- Demo 1: concurrency vs parallelism, made concrete -----------------------
// hardware_concurrency() is the number of threads that can truly run at once
// (roughly, the core/hyperthread count). If it is >1, threads you spawn can
// execute in parallel; if it were 1, the same code is still concurrent but the
// OS would time-slice one core between the threads.
void demo_concurrency_vs_parallelism() {
    std::cout << "Demo 1: concurrency vs parallelism\n";
    const unsigned hw = std::thread::hardware_concurrency();
    std::cout << "  hardware_concurrency() = " << hw
              << "  (threads that can run at the SAME instant)\n";
    std::cout << "  concurrency = tasks in progress over a period (needs no extra cores)\n";
    std::cout << "  parallelism = tasks executing at the same instant (needs >1 core)\n";
    std::cout << "  => on this machine, spawned threads "
              << (hw > 1 ? "CAN run in parallel" : "are time-sliced on one core")
              << "\n";
}

// --- Demo 2: threads of one process share memory -----------------------------
// Every worker captures the SAME `shared` object by reference. There is only one
// address; all threads read and write it. (We serialize the writes here with an
// atomic purely so this demo itself is race-free -- the racy version is Demo 3.)
void demo_shared_address_space() {
    std::cout << "Demo 2: threads share the process address space\n";
    std::atomic<int> shared{0};
    const int* addr = reinterpret_cast<const int*>(&shared);
    std::vector<std::thread> ts;
    for (int i = 0; i < 4; ++i) {
        ts.emplace_back([&shared] { shared.fetch_add(1, std::memory_order_relaxed); });
    }
    for (auto& t : ts) t.join();
    std::cout << "  4 threads all incremented the one object at " << addr
              << " -> value=" << shared.load() << " (each saw the others' writes)\n";
}

// --- Demo 3: the data race, shown then fixed ---------------------------------
// `++counter` is really three steps: load counter into a register, add 1, store
// it back. With no synchronization two threads can both load the same old value,
// both add 1, both store -- two increments collapse into one ("lost update").
//
// We declare `counter` volatile ONLY so the race is visible under -O2: volatile
// forces each ++ to actually touch memory (the optimizer may otherwise collapse
// the whole loop into one `counter += per_thread`, hiding the bug). volatile is
// NOT synchronization -- it gives no atomicity and no happens-before -- so this
// is still a genuine data race and still Undefined Behavior. It is a DELIBERATE
// race for teaching, and is why Day 1 is excluded from the ThreadSanitizer run.
long long run_racy_counter(int n_threads, int per_thread) {
    volatile long long counter = 0;  // deliberately unsynchronized (UB when raced)
    std::vector<std::thread> ts;
    for (int t = 0; t < n_threads; ++t) {
        ts.emplace_back([&counter, per_thread] {
            // counter = counter + 1 is load-modify-store: the racy part.
            for (int i = 0; i < per_thread; ++i) counter = counter + 1;  // RACE (UB)
        });
    }
    for (auto& t : ts) t.join();
    return counter;
}

// The fix: make the whole read-modify-write indivisible with std::atomic. Now
// no update can be lost, so we always get exactly expected.
long long run_atomic_counter(int n_threads, int per_thread) {
    std::atomic<long long> counter{0};
    std::vector<std::thread> ts;
    for (int t = 0; t < n_threads; ++t) {
        ts.emplace_back([&counter, per_thread] {
            for (int i = 0; i < per_thread; ++i)
                counter.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& t : ts) t.join();
    return counter.load();
}

void demo_data_race() {
    std::cout << "Demo 3: the shared-counter data race (failure, then fix)\n";
    constexpr int kThreads = 4;
    constexpr int kPer = 10000;
    constexpr long long kExpected = static_cast<long long>(kThreads) * kPer;

    long long racy = run_racy_counter(kThreads, kPer);
    std::cout << "  racy  : expected=" << kExpected << " actual=" << racy
              << (racy == kExpected ? "  (got lucky this run -- still UB!)\n"
                                    : "  <- updates were LOST\n");

    long long fixed = run_atomic_counter(kThreads, kPer);
    std::cout << "  atomic: expected=" << kExpected << " actual=" << fixed
              << (fixed == kExpected ? "  <- correct, every run\n" : "  BUG\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 1: Concurrency Fundamentals\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_concurrency_vs_parallelism();
    std::cout << '\n';
    curriculum::demo_shared_address_space();
    std::cout << '\n';
    curriculum::demo_data_race();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Concurrency = tasks in progress together; parallelism = tasks\n"
        "     executing at the same instant. Parallelism needs >1 core.\n"
        "  2. Threads of one process share its address space (heap, globals);\n"
        "     that sharing is both the point and the hazard.\n"
        "  3. `++x` is load-modify-store, not atomic. Two threads racing it lose\n"
        "     updates: expected=40000, actual can be lower.\n"
        "  4. A data race in C++ is Undefined Behavior, not merely a wrong value.\n"
        "     Fix it with a synchronization primitive (here, std::atomic).\n"
        "  5. std::thread gives true multi-core parallelism (unlike CPython's\n"
        "     GIL) -- and hands you full responsibility for synchronization.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - CppCon 2020, "Back to Basics: Concurrency" (Arthur O'Dwyer) — a
//   guided tour of the whole C++ concurrency toolkit: threads, mutexes,
//   atomics, condition variables, and the memory model
//   https://www.youtube.com/watch?v=F6Ipn7gCOsY
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.2 —
//   launching and managing std::thread; join vs detach; passing args
// - cppreference: std::thread — the core thread type, its lifetime
//   rules, and why an un-joined thread calls std::terminate
//   https://en.cppreference.com/w/cpp/thread/thread
// =============================================================================
