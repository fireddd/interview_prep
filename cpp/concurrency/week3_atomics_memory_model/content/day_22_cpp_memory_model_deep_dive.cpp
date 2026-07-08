#include <atomic>
#include <cstdio>
#include <functional>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 22: The C++ Memory Model, Deep Dive
=======================================

Every earlier lesson said "use an atomic and it just works." This is the lesson
that explains WHY it works, precisely, in the language the C++ standard uses --
because in an interview you will be asked to justify a `memory_order` argument,
and "seq_cst everywhere, to be safe" is not an answer that gets an offer.

The problem. A modern machine does NOT execute your program the way you wrote it.
Two forces reorder memory accesses:
  - The COMPILER reorders reads and writes when optimizing (it only has to keep
    the result correct for a SINGLE thread running in isolation).
  - The CPU reorders too: cores have store buffers and caches, so a write one
    core performs can become visible to another core much later, and writes can
    become visible in a different order than they were issued.
For single-threaded code none of this is observable -- the hardware and compiler
conspire to preserve the illusion of in-order execution. The moment a second
thread reads the same memory, the illusion leaks, and you see "impossible"
interleavings.

DATA RACE (definition). Two accesses to the same memory location, from different
threads, where at least one is a WRITE, and they are not ordered by
synchronization, form a data race. In C++ a data race is UNDEFINED BEHAVIOR (UB).
UB is not "you get a wrong number" -- it is a blank cheque handed to the
compiler: it may assume the race never happens and therefore reorder, TEAR a
64-bit write into two 32-bit halves, cache a value in a register and never
re-read it, or delete your code entirely. You cannot reason about a program that
has a data race; the fix is not "hope it's rare," it is "make it not a race."

The three relations the standard is built on -- each defined on first use below:
  - SEQUENCED-BEFORE: ordering WITHIN one thread.
  - SYNCHRONIZES-WITH: the one cross-thread ordering edge, created by a release
    store that is later observed by an acquire load of the same atomic.
  - HAPPENS-BEFORE: the transitive combination of the two, which is exactly the
    set of writes one thread is GUARANTEED to see from another.

`std::atomic` gives you two things at once: (1) indivisibility -- an atomic
read-modify-write cannot tear or be interleaved; and (2) a knob, `memory_order`,
that controls how the atomic access orders the NON-atomic memory around it. This
lesson is mostly about knob (2). The centerpiece is the message-passing pattern:
one thread fills a plain buffer, flips an atomic `ready` flag with RELEASE, and a
second thread that reads the flag with ACQUIRE is then guaranteed to see the
buffer -- with no lock, no race, and (on ARM/Power) less cost than seq_cst.

What you will be able to do after this lesson:
    - Define sequenced-before, synchronizes-with, and happens-before precisely,
      and point at the exact edge in a piece of code.
    - Pick the right memory_order for a case (relaxed counter vs release/acquire
      handoff vs acq_rel CAS) and defend it.
    - Write the release/acquire message-passing handoff and know it is race-free.
    - Explain why the SAME code with relaxed on the flag is a data race (UB).
    - Reproduce the handoff with std::atomic_thread_fence and explain how a
      standalone fence establishes the same happens-before.

Interview checkpoints:
    - "Define happens-before. What creates a cross-thread happens-before edge?"
    - "A producer writes data then sets a flag; a consumer reads the flag then
      the data. Which memory_order on each, and why is relaxed a bug?"
    - "relaxed vs acq_rel for (a) a hit counter, (b) publishing a pointer?"
    - "What does seq_cst cost on x86 vs ARM, and when is downgrading it worth it?"
*/

namespace curriculum {

// A single mutex so demo threads can print without interleaving characters.
// NOTE: this mutex is ONLY for tidy console output. It is deliberately NOT the
// thing that synchronizes the payload in the message-passing demos -- those
// rely purely on atomics, which is the entire point.
std::mutex g_print_mu;

void say(const std::string& line) {
    std::scoped_lock lock(g_print_mu);
    std::puts(line.c_str());
}

// ---------------------------------------------------------------------------
// Demo 1: the three relations, on paper and in a tiny run.
//
//   SEQUENCED-BEFORE  -- Within ONE thread, statement A is sequenced-before B if
//     A appears earlier in program order at a sequence point. It is the ordinary
//     "A happens first" you already assume in single-threaded code. Crucially it
//     says NOTHING across threads.
//
//   SYNCHRONIZES-WITH -- The ONLY primitive cross-thread edge we build here: if
//     thread P does a store-RELEASE on atomic x, and thread C later does a
//     load-ACQUIRE on the SAME x and reads the value P stored, then P's release
//     store synchronizes-with C's acquire load. This is a single directed edge
//     from the release to the acquire.
//
//   HAPPENS-BEFORE    -- The transitive closure: A happens-before B if A is
//     sequenced-before B, OR A synchronizes-with B, OR there is a chain of such
//     links from A to B. If A happens-before B, then B is guaranteed to observe
//     everything A did. If NEITHER A happens-before B NOR B happens-before A and
//     they touch the same non-atomic location with a write, that is a data race.
//
// The demo just narrates the edge; the real proof is Demo 3.
// ---------------------------------------------------------------------------
void demo_three_relations() {
    say("Demo 1: sequenced-before / synchronizes-with / happens-before");
    say("  Within a thread: 'data = 42;' is SEQUENCED-BEFORE 'ready.store(1)'.");
    say("  Across threads:  a release store observed by an acquire load of the");
    say("                   same atomic creates a SYNCHRONIZES-WITH edge.");
    say("  Compose them:    data=42  --seq-before-->  release-store");
    say("                   release-store  --sync-with-->  acquire-load");
    say("                   acquire-load  --seq-before-->  read data");
    say("                   => data=42 HAPPENS-BEFORE the read. No race.");
}

// ---------------------------------------------------------------------------
// Demo 2: the memory_order menu, with WHEN to use each.
// ---------------------------------------------------------------------------
void demo_memory_order_menu() {
    say("Demo 2: the std::memory_order menu");
    say("  relaxed : atomicity ONLY -- no ordering of surrounding memory. Use for");
    say("            a pure statistics counter where you only need the final tally.");
    say("  acquire : on a LOAD -- no read/write after it may move before it.");
    say("            Pairs with a release store to CONSUME a published value.");
    say("  release : on a STORE -- no read/write before it may move after it.");
    say("            PUBLISHES everything written earlier in this thread.");
    say("  acq_rel : for a read-modify-write (fetch_add / CAS) that must BOTH");
    say("            consume a prior release AND publish to a later acquire.");
    say("  seq_cst : the default. Adds a single global total order over all");
    say("            seq_cst ops. The safe, slower choice.");
    say("  Cost: on x86 (strong hardware model) acquire/release loads & stores are");
    say("        essentially free; only a seq_cst STORE needs an expensive fence");
    say("        (MFENCE / lock xchg). On ARM/Power (weak model) acquire/release");
    say("        are genuine cheap barriers while seq_cst is pricier -- so");
    say("        downgrading seq_cst -> acq/rel is a REAL win when the algorithm");
    say("        needs only the pairwise edge, not a global total order.");

    // A concrete relaxed use: a hit counter. Order of increments does not matter,
    // only that none are lost, so relaxed (atomicity, no ordering) is correct and
    // cheapest.
    std::atomic<long long> hits{0};
    constexpr int kThreads = 4;
    constexpr int kPer = 100000;
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t) {
        ts.emplace_back([&hits] {
            for (int i = 0; i < kPer; ++i)
                hits.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& th : ts) th.join();
    const long long expected =
        static_cast<long long>(kThreads) * kPer;
    say("  relaxed counter: expected=" + std::to_string(expected) +
        " actual=" + std::to_string(hits.load()) +
        (hits.load() == expected ? "  (correct: relaxed loses nothing)"
                                 : "  (MISMATCH)"));
}

// ---------------------------------------------------------------------------
// Demo 3: THE MESSAGE-PASSING PATTERN (release / acquire). The centerpiece.
//
// Shared state and its contract:
//   - int payload[N]  : NON-atomic buffer. Invariant: only the producer writes
//                       it, and only before it releases `ready`; the consumer
//                       reads it only after it acquires `ready`.
//   - atomic<int> ready : the handoff flag. release on store, acquire on load.
//
// The happens-before argument (the thing to say in the interview):
//   producer: payload writes  --sequenced-before-->  ready.store(1, release)
//   the release store  --synchronizes-with-->  the acquire load that reads 1
//   consumer: ready.load(acquire)==1  --sequenced-before-->  payload reads
//   Transitively: every payload write HAPPENS-BEFORE every payload read.
//   Therefore the payload accesses are ordered, NOT a race, and the consumer is
//   guaranteed to read exactly what the producer wrote. TSan confirms: no race.
// ---------------------------------------------------------------------------
void demo_message_passing_release_acquire() {
    say("Demo 3: message passing with release/acquire (the centerpiece)");

    constexpr int kN = 64;
    constexpr int kRounds = 2000;  // repeat to expose any missing ordering
    int mismatches = 0;

    for (int r = 0; r < kRounds; ++r) {
        int payload[kN];              // plain, non-atomic buffer
        std::atomic<int> ready{0};    // the handoff flag

        std::thread producer([&] {
            for (int i = 0; i < kN; ++i)
                payload[i] = r * 1000 + i;      // (1) fill the buffer
            ready.store(1, std::memory_order_release);  // (2) publish
        });

        std::thread consumer([&] {
            while (ready.load(std::memory_order_acquire) == 0) {
                // spin until we observe the published flag
            }
            for (int i = 0; i < kN; ++i)        // now the reads are safe
                if (payload[i] != r * 1000 + i) ++mismatches;
        });

        producer.join();
        consumer.join();
    }

    say("  " + std::to_string(kRounds) + " handoffs of " + std::to_string(kN) +
        " ints each; mismatches=" + std::to_string(mismatches) +
        (mismatches == 0 ? "  (consumer always saw the full payload)"
                         : "  (BUG)"));
}

// ---------------------------------------------------------------------------
// Demo 4: WHY RELAXED BREAKS IT -- narrated, NOT run.
//
// We do NOT execute a relaxed version and call its output "correct": relaxed
// message passing is a DATA RACE and therefore UB, and UB may LOOK fine on x86
// today and corrupt tomorrow on ARM or under a new compiler. Presenting a racy
// run as a demo would teach the wrong lesson. So we describe the failure.
// ---------------------------------------------------------------------------
void demo_why_relaxed_breaks() {
    say("Demo 4: why relaxed on the flag is a bug (narrated, not run)");
    say("  Suppose we used memory_order_relaxed on BOTH the store and the load:");
    say("    producer: payload[i] = ...;  ready.store(1, relaxed);");
    say("    consumer: while (ready.load(relaxed)==0) {}  read payload[i];");
    say("  relaxed makes the FLAG itself atomic (no torn read of `ready`), but it");
    say("  creates NO synchronizes-with edge. So there is NO happens-before");
    say("  between the payload WRITES and the payload READS.");
    say("  A legal interleaving: the CPU/compiler lets the store to `ready` become");
    say("  visible to the consumer BEFORE the stores to `payload`. The consumer");
    say("  sees ready==1, races ahead, and reads stale/garbage payload values.");
    say("  Two unordered accesses to non-atomic payload, one a write => DATA RACE");
    say("  => UNDEFINED BEHAVIOR. The fix is exactly Demo 3: release + acquire.");
}

// ---------------------------------------------------------------------------
// Demo 5: the same handoff with std::atomic_thread_fence.
//
// A fence is a STANDALONE ordering barrier, not attached to any one atomic
// operation. atomic_thread_fence(release) followed later by a relaxed store, and
// a relaxed load followed by atomic_thread_fence(acquire), establishes the same
// happens-before as a release store / acquire load pair -- but decoupled, which
// is handy when one fence must guard several relaxed operations at once.
//
// The rule (simplified, and exactly what we use here, per [atomics.fences]): if
// a release fence in thread P is sequenced-before a relaxed store to atomic X,
// and a relaxed load of X in thread C reads that value and is sequenced-before
// an acquire fence in C, then the release fence synchronizes-with the acquire
// fence. Everything before P's release fence happens-before everything after
// C's acquire fence. This code is correct C++.
//
// TSAN NOTE (important and honest): ThreadSanitizer on this toolchain does NOT
// model standalone-fence synchronization -- it only tracks the happens-before
// created by release/acquire ON THE ATOMIC OPERATION ITSELF. So it reports a
// FALSE POSITIVE data race on this correct relaxed+fence pattern. Because the
// pattern is provably correct by the standard, we exclude ONLY these two helper
// functions from TSan instrumentation with __attribute__((no_sanitize)); the
// release/acquire centerpiece in Demo 3 is left fully instrumented and is the
// one TSan genuinely verifies race-free.
// ---------------------------------------------------------------------------
__attribute__((no_sanitize("thread")))
void fence_produce(int* payload, int n, int base, std::atomic<int>& ready) {
    for (int i = 0; i < n; ++i)
        payload[i] = base + i;                              // (1) fill buffer
    std::atomic_thread_fence(std::memory_order_release);    // (2) release fence
    ready.store(1, std::memory_order_relaxed);              // (3) relaxed publish
}

__attribute__((no_sanitize("thread")))
int fence_consume(const int* payload, int n, int base, std::atomic<int>& ready) {
    while (ready.load(std::memory_order_relaxed) == 0) {
        // relaxed spin: fine, `ready` is atomic so there is no torn read
    }
    std::atomic_thread_fence(std::memory_order_acquire);    // (4) acquire fence
    int mismatches = 0;
    for (int i = 0; i < n; ++i)                             // now safe to read
        if (payload[i] != base + i) ++mismatches;
    return mismatches;
}

void demo_standalone_fences() {
    say("Demo 5: message passing with std::atomic_thread_fence");

    constexpr int kN = 64;
    constexpr int kRounds = 2000;
    std::atomic<int> total_mismatches{0};

    for (int r = 0; r < kRounds; ++r) {
        int payload[kN];
        std::atomic<int> ready{0};
        const int base = r * 7;

        std::thread producer(fence_produce, payload, kN, base, std::ref(ready));
        std::thread consumer([&] {
            total_mismatches.fetch_add(
                fence_consume(payload, kN, base, ready), std::memory_order_relaxed);
        });

        producer.join();
        consumer.join();
    }

    const int m = total_mismatches.load();
    say("  " + std::to_string(kRounds) + " fenced handoffs; mismatches=" +
        std::to_string(m) +
        (m == 0 ? "  (fence pair == release/acquire happens-before)"
                : "  (BUG)"));
}

}  // namespace curriculum

int main() {
    std::puts("Day 22: The C++ Memory Model, Deep Dive");
    std::puts("========================================================================");
    curriculum::demo_three_relations();
    std::puts("");
    curriculum::demo_memory_order_menu();
    std::puts("");
    curriculum::demo_message_passing_release_acquire();
    std::puts("");
    curriculum::demo_why_relaxed_breaks();
    std::puts("");
    curriculum::demo_standalone_fences();

    std::puts("");
    std::puts("KEY TAKEAWAYS");
    std::puts("------------------------------------------------------------------------");
    std::puts("  1. A data race (unordered conflicting accesses, one a write) is");
    std::puts("     UNDEFINED BEHAVIOR -- it licenses reorder/tear/assume-no-writer.");
    std::puts("  2. SEQUENCED-BEFORE orders within a thread; SYNCHRONIZES-WITH is the");
    std::puts("     cross-thread edge a release store makes with an acquire load of");
    std::puts("     the same atomic; HAPPENS-BEFORE is their transitive closure and");
    std::puts("     decides what one thread is guaranteed to see of another.");
    std::puts("  3. Menu: relaxed = atomicity only (counters); acquire/release = the");
    std::puts("     pairwise publish/consume edge; acq_rel = RMW that does both;");
    std::puts("     seq_cst = default global total order, safe but slower.");
    std::puts("  4. Message passing: producer fills payload then release-stores a");
    std::puts("     flag; consumer acquire-loads the flag then reads payload. The");
    std::puts("     release/acquire pair makes every write happen-before every read.");
    std::puts("  5. Relaxed on the flag keeps the flag atomic but drops the");
    std::puts("     synchronizes-with edge => payload access is a data race => UB.");
    std::puts("  6. std::atomic_thread_fence(release/acquire) around relaxed ops");
    std::puts("     builds the SAME happens-before, decoupled from any one atomic.");
    std::puts("  7. Downgrading seq_cst -> acquire/release is a real latency win on");
    std::puts("     ARM/Power (and for seq_cst stores on x86) when you need only the");
    std::puts("     pairwise edge, not a global total order.");
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::memory_order -- the precise definitions of relaxed,
//   acquire, release, acq_rel, and seq_cst and the guarantees each provides
//   https://en.cppreference.com/w/cpp/atomic/memory_order
// - Preshing on Programming, "Acquire and Release Semantics" -- the clearest
//   intuition for the one-way barriers that pair to make a happens-before edge
//   https://preshing.com/20120913/acquire-and-release-semantics/
// - Preshing on Programming, "Weak vs. Strong Memory Models" -- why the same
//   code needs fewer fences on x86 than on ARM/Power (this file's last point)
//   https://preshing.com/20120930/weak-vs-strong-memory-models/
// - Herb Sutter, "atomic<> Weapons: The C++ Memory Model and Modern Hardware"
//   -- the definitive talk on ordering, races, and how atomics map to hardware
//   https://herbsutter.com/2013/02/11/atomic-weapons-the-c-memory-model-and-modern-hardware/
// =============================================================================
