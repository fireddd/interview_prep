#include <atomic>
#include <cstdint>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 22b: volatile Is Not a Concurrency Primitive
===============================================

This is one of the four questions that show up in essentially every senior C++
loop, and it is a filter: an interviewer asks it precisely because a large number
of otherwise-competent candidates learned `volatile` from Java or from 1990s C
and never unlearned it. You need the answer cold, and you need it in terms of
what the compiler and the CPU actually do.

WHAT volatile ACTUALLY MEANS IN C++. It means: "accesses to this object are
observable side effects of the abstract machine, so do not add, remove, or
combine them." Concretely, the compiler must emit a real load for every read and
a real store for every write; it may not cache the value in a register across
statements, may not hoist a load out of a loop, and may not fold two writes into
one. That is the ENTIRE guarantee. It is a compiler instruction about code
generation for that one object. It says nothing whatsoever about other threads.

WHAT IT DOES NOT GIVE YOU, and these are the three the interviewer wants:

1. NO ATOMICITY. `volatile long x; ++x;` is still a load, an add, and a store --
   three separate operations with a window between them. Two threads interleave
   in that window and updates are lost. volatile guarantees the load and the
   store happen; it does not fuse them into one indivisible operation. Only a
   read-modify-write instruction (which is what std::atomic::fetch_add compiles
   to: `lock xadd` on x86, an LL/SC or LSE `ldadd` on ARM) does that.

2. NO ORDERING AGAINST OTHER OBJECTS. Volatile accesses are ordered with respect
   to *each other* in the abstract machine, but non-volatile accesses can be
   freely reordered around them by the compiler -- and, far more importantly, the
   CPU can reorder anything it likes regardless of what the compiler emitted.
   volatile emits no fence. On a weakly-ordered machine (ARM, POWER -- including
   the Apple Silicon this repo builds on) a `volatile` publication flag simply
   does not work: the reader can observe the flag set while the payload stores
   are still invisible to it.

3. NO CACHE-COHERENCE MAGIC. The most persistent myth is that volatile "reads
   from memory instead of the cache" or "prevents caching." Cache coherence is a
   hardware protocol (MESI) that is always on and that no keyword can switch off
   or bypass. A normal load already sees other cores' writes once they are
   coherent. The problem was never staleness in the cache; it was the compiler
   keeping the value in a REGISTER, and reordering. volatile fixes only the
   first.

WHY THE MYTH IS SO STICKY: Java and C# spell something quite different with the
same word. Java's `volatile` has sequentially-consistent semantics -- it is
roughly C++'s `std::atomic<T>` with memory_order_seq_cst, complete with fences.
So a Java developer's intuition is correct in Java and wrong in C++, and the two
languages give no hint that the keyword diverged.

WHERE volatile IS STILL CORRECT -- and you should volunteer these, because
knowing the legitimate uses is what distinguishes "I know the trap answer" from
"I understand the keyword":
    - MEMORY-MAPPED I/O. A device register at a fixed address changes outside the
      program; reading it twice must produce two bus cycles, and writing it is
      the side effect. This is what volatile was invented for.
    - SIGNAL HANDLERS. `volatile sig_atomic_t` is the one type the C and C++
      standards let you touch from a handler and read in the main loop.
    - setjmp/longjmp. Locals that must survive a longjmp need volatile.
    - `asm volatile(...)` -- a DIFFERENT use of the keyword, qualifying an inline
      asm statement so it is not optimized away or reordered by the compiler.
      That is where a compiler barrier comes from, and it is unrelated to
      volatile on an object.

THE ANSWER IN ONE SENTENCE, for the interview: volatile stops the compiler
caching a value in a register, and that is all -- it provides neither atomicity
nor ordering, emits no fence, and has nothing to do with cache coherence; use
std::atomic, which gives you all three and lets you choose the ordering cost.

This file demonstrates 1 and 2 rather than asserting them.

A NOTE ON WHAT YOU WILL SEE: Demo 1 (lost updates) fails reliably everywhere.
Demo 2 (reordering) is architecture-dependent -- on x86, TSO gives ordinary
loads and stores acquire/release semantics for free, so the broken code usually
*appears* to work and the bug ships to your ARM box. This file reports honestly
whether it observed the failure on this machine, because "I couldn't reproduce
it" is exactly how this bug reaches production.

WARNING: the racy demos below contain deliberate data races and are undefined
behavior by construction. That is the lesson. Do not copy them; and expect
-fsanitize=thread to flag them, which is itself the point.

What you will be able to do after this lesson:
    - State precisely what volatile guarantees and what it does not.
    - Demonstrate lost updates on a volatile counter.
    - Explain why a volatile publication flag is broken on ARM but "works" on x86.
    - Name the legitimate uses of volatile and distinguish `asm volatile`.

Interview checkpoints:
    - "Why is volatile not enough for thread safety?" -> no atomicity, no
      ordering/fences, and coherence was never the problem; it only stops
      register caching.
    - "Isn't volatile like Java's volatile?" -> no; Java's is seq_cst atomic.
    - "When would you use volatile then?" -> MMIO, sig_atomic_t, setjmp locals.
    - "What does `asm volatile("" ::: "memory")` do?" -> a COMPILER barrier only;
      it emits no CPU fence.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- Demo 1: no atomicity ----------------------------------------------------
// The invariant: after T threads each add kPerThread, the counter should be
// T * kPerThread. The volatile version has no primitive protecting it, so the
// invariant does not hold. The atomic version uses a single read-modify-write
// instruction, which is indivisible.

constexpr int kThreads = 4;
constexpr int kPerThread = 200000;

volatile std::int64_t g_volatile_counter = 0;   // DELIBERATELY racy
std::atomic<std::int64_t> g_atomic_counter{0};

void demo_no_atomicity() {
    std::cout << "Demo 1: volatile gives you no atomicity (lost updates)\n";

    g_volatile_counter = 0;
    {
        std::vector<std::thread> ts;
        ts.reserve(kThreads);
        for (int t = 0; t < kThreads; ++t) {
            ts.emplace_back([] {
                for (int i = 0; i < kPerThread; ++i) {
                    // Written out long-hand to make the three operations
                    // visible: a load, an add, and a store. The window between
                    // the load and the store is where other threads' updates
                    // die. (C++20 DEPRECATED `++x` on a volatile -- P1152 --
                    // for exactly this reason: the compound form reads as one
                    // indivisible operation and is not one.)
                    g_volatile_counter = g_volatile_counter + 1;
                }
            });
        }
        for (auto& t : ts) t.join();
    }

    g_atomic_counter.store(0, std::memory_order_relaxed);
    {
        std::vector<std::thread> ts;
        ts.reserve(kThreads);
        for (int t = 0; t < kThreads; ++t) {
            ts.emplace_back([] {
                for (int i = 0; i < kPerThread; ++i) {
                    // relaxed is correct HERE: we need atomicity of the
                    // increment, but no ordering relative to any other datum.
                    // This compiles to `lock xadd` (x86) / `ldadd` (ARM LSE).
                    g_atomic_counter.fetch_add(1, std::memory_order_relaxed);
                }
            });
        }
        for (auto& t : ts) t.join();
    }

    const std::int64_t expected =
        static_cast<std::int64_t>(kThreads) * kPerThread;
    std::cout << "  expected                  = " << expected << '\n';
    std::cout << "  volatile int64 counter    = " << g_volatile_counter
              << "   (lost "
              << (expected - static_cast<std::int64_t>(g_volatile_counter))
              << " updates)\n";
    std::cout << "  atomic<int64> fetch_add   = "
              << g_atomic_counter.load(std::memory_order_relaxed)
              << "   <- exact, every time\n";
    std::cout << "  volatile forced a real load and a real store. It did not\n"
                 "  make load-add-store indivisible, because that is not what it\n"
                 "  is for.\n";
}


// --- Demo 2: no ordering, no fence -------------------------------------------
// The classic publication handshake: fill a payload, then set a flag; the reader
// waits for the flag, then reads the payload. With volatile there is no
// happens-before edge between the payload stores and the flag store, so the
// reader may see the flag without seeing the payload.

constexpr int kSlots = 16;
constexpr int kRounds = 200000;

int   g_payload_plain[kSlots];              // plain, DELIBERATELY unsynchronized
volatile int g_flag_volatile = 0;

int   g_payload_atomic[kSlots];
std::atomic<int> g_flag_atomic{0};

// Returns how many times the reader saw the flag but a stale payload.
long run_volatile_handshake() {
    for (int& slot : g_payload_plain) slot = 0;
    g_flag_volatile = 0;

    long stale = 0;
    std::thread writer([] {
        for (int r = 1; r <= kRounds; ++r) {
            for (int& slot : g_payload_plain) slot = r;
            // NO RELEASE FENCE IS EMITTED HERE. volatile orders this store
            // against other *volatile* accesses in the abstract machine; it
            // does nothing to stop the CPU making it visible before the
            // payload stores above.
            g_flag_volatile = r;
        }
    });
    std::thread reader([&stale] {
        int last = 0;
        for (;;) {
            const int f = g_flag_volatile;      // NO ACQUIRE FENCE EITHER
            if (f == last) continue;
            last = f;
            for (const int slot : g_payload_plain) {
                if (slot < f) { ++stale; break; }   // saw flag, not the payload
            }
            if (f == kRounds) break;
        }
    });
    writer.join();
    reader.join();
    return stale;
}

long run_atomic_handshake() {
    for (int& slot : g_payload_atomic) slot = 0;
    g_flag_atomic.store(0, std::memory_order_relaxed);

    long stale = 0;
    std::thread writer([] {
        for (int r = 1; r <= kRounds; ++r) {
            for (int& slot : g_payload_atomic) slot = r;
            // RELEASE: every write above is visible to any thread that performs
            // an ACQUIRE load of this same variable and sees this value. That
            // is the happens-before edge volatile cannot create.
            g_flag_atomic.store(r, std::memory_order_release);
        }
    });
    std::thread reader([&stale] {
        int last = 0;
        for (;;) {
            const int f = g_flag_atomic.load(std::memory_order_acquire);
            if (f == last) continue;
            last = f;
            for (const int slot : g_payload_atomic) {
                if (slot < f) { ++stale; break; }
            }
            if (f == kRounds) break;
        }
    });
    writer.join();
    reader.join();
    return stale;
}

void demo_no_ordering() {
    std::cout << "Demo 2: volatile emits no fence (broken publication)\n";

    const long stale_volatile = run_volatile_handshake();
    const long stale_atomic = run_atomic_handshake();

    std::cout << "  volatile flag + plain payload: " << stale_volatile
              << " stale reads in " << kRounds << " rounds\n";
    std::cout << "  release/acquire atomic flag:   " << stale_atomic
              << " stale reads in " << kRounds << " rounds\n";

#if defined(__x86_64__) || defined(_M_X64)
    std::cout << "  You are on x86-64. Its memory model (TSO) already gives\n"
                 "  ordinary loads acquire and ordinary stores release\n"
                 "  semantics, so the volatile version usually shows ZERO stale\n"
                 "  reads -- and is still wrong. It is undefined behavior, the\n"
                 "  compiler is free to reorder the plain payload stores, and it\n"
                 "  breaks the moment it runs on ARM.\n";
#elif defined(__aarch64__)
    std::cout << "  You are on AArch64, which is weakly ordered. If the number\n"
                 "  above is non-zero you have just watched the CPU reorder a\n"
                 "  publication. If it is zero, that is luck and microarchitecture,\n"
                 "  not correctness -- the code is still undefined behavior.\n";
#endif
    std::cout << "  The atomic version's zero is GUARANTEED by the standard, not\n"
                 "  observed. That difference is the whole answer.\n";
}


// --- Demo 3: where volatile is actually correct ------------------------------
void demo_legitimate_uses() {
    std::cout << "Demo 3: what volatile is genuinely for (commentary)\n";
    std::cout <<
        "  MMIO         volatile std::uint32_t* reg = ...;\n"
        "                 *reg = 1;  x = *reg;   // two real bus cycles; the\n"
        "                 device changes the value outside the program, so the\n"
        "                 compiler must not cache or coalesce these.\n"
        "  SIGNALS      volatile sig_atomic_t shutdown = 0;   // the one type a\n"
        "                 handler may set and the main loop may read.\n"
        "  setjmp       locals modified between setjmp and longjmp need volatile\n"
        "                 or their values are indeterminate after the longjmp.\n"
        "  asm volatile A DIFFERENT USE OF THE KEYWORD. It qualifies an inline\n"
        "                 asm STATEMENT, telling the compiler not to delete or\n"
        "                 move it. asm volatile(\"\" ::: \"memory\") is a COMPILER\n"
        "                 barrier -- it emits no instruction and no CPU fence.\n"
        "                 Do not confuse it with volatile on an object, and do\n"
        "                 not confuse either with mfence / dmb ish.\n";
}

void demo_java_confusion() {
    std::cout << "Demo 4: why everyone gets this wrong (commentary)\n";
    std::cout <<
        "  Java / C# volatile  ~=  C++ std::atomic<T> with memory_order_seq_cst.\n"
        "     It is a full-fledged concurrency primitive: atomic for 32/64-bit\n"
        "     values, and it establishes happens-before with fences.\n"
        "  C++ volatile        ~=  'do not cache this in a register'. No\n"
        "     atomicity, no fences, no happens-before.\n"
        "  Same word, different contract, no diagnostic when you carry the Java\n"
        "  intuition across. If you learned volatile from Java, this is the one\n"
        "  fact to overwrite.\n"
        "  (Related trap: `std::atomic<T>` is lock-free only if\n"
        "   is_always_lock_free is true -- a big struct silently takes a mutex.)\n";
    std::cout << "  atomic<int64>::is_always_lock_free = " << std::boolalpha
              << std::atomic<std::int64_t>::is_always_lock_free << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 22b: volatile Is Not a Concurrency Primitive\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "what volatile actually guarantees: no register caching, nothing more",
        "no atomicity: ++x is still load-add-store (lost updates)",
        "no ordering: volatile emits no fence, so publication breaks on ARM",
        "no cache-coherence role: MESI is hardware and always on",
        "legitimate uses: MMIO, sig_atomic_t, setjmp -- and asm volatile",
        "why Java's volatile (seq_cst atomic) creates the misconception"
    });
    curriculum::demo_no_atomicity();
    std::cout << '\n';
    curriculum::demo_no_ordering();
    std::cout << '\n';
    curriculum::demo_legitimate_uses();
    std::cout << '\n';
    curriculum::demo_java_confusion();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. volatile means 'every access is an observable side effect, do not\n"
        "     add, remove, or combine them'. It is a codegen instruction for one\n"
        "     object, not a threading primitive.\n"
        "  2. NO ATOMICITY: ++x on a volatile is load-add-store; Demo 1 loses\n"
        "     hundreds of thousands of updates.\n"
        "  3. NO ORDERING: volatile emits no fence, so a volatile publication\n"
        "     flag has no happens-before edge. It often 'works' on x86 because\n"
        "     TSO is doing the work, then breaks on ARM.\n"
        "  4. NO COHERENCE ROLE: MESI is hardware and always on. volatile never\n"
        "     had anything to do with 'reading from memory not cache'.\n"
        "  5. Use std::atomic and CHOOSE the ordering: relaxed for a counter,\n"
        "     release/acquire to publish a payload, seq_cst only when you need a\n"
        "     total order across several atomics and cannot prove less suffices.\n"
        "  6. volatile is still correct for MMIO, volatile sig_atomic_t, and\n"
        "     setjmp locals. `asm volatile` is a different use of the word and is\n"
        "     a COMPILER barrier only.\n"
        "  7. Java's volatile is seq_cst atomic. That is why this question filters.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — volatile: read the "Note" that volatile is not usable for
//   inter-thread communication and does not establish ordering.
//   https://en.cppreference.com/w/cpp/language/cv
// - Hans Boehm, "Threads Cannot Be Implemented As a Library" (PLDI 2005) — the
//   paper that established why compiler-level keywords cannot substitute for a
//   language memory model.
//   https://www.hpl.hp.com/techreports/2004/HPL-2004-209.pdf
// - Linux kernel — Documentation/process/volatile-considered-harmful.rst: the
//   kernel's own ban on volatile for concurrency, and what to use instead.
//   https://www.kernel.org/doc/html/latest/process/volatile-considered-harmful.html
// - C++ Core Guidelines CP.8 / CP.200 — "Don't try to use volatile for
//   synchronization" and "Use volatile only to talk to non-C++ memory".
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp8-dont-try-to-use-volatile-for-synchronization
// - JSR-133 Java Memory Model FAQ — what Java's volatile actually promises, so
//   you can name the difference precisely rather than vaguely.
//   https://www.cs.umd.edu/~pugh/java/memoryModel/jsr-133-faq.html
// =============================================================================
