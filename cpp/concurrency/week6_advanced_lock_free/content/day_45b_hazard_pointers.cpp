#include <atomic>
#include <cstdint>
#include <iostream>
#include <optional>
#include <string>
#include <thread>
#include <unordered_set>
#include <vector>

/*
Day 45b: Safe Memory Reclamation -- Hazard Pointers (and Epochs)
===============================================================

Days 42-43 built a Treiber stack and a Michael-Scott queue and then DODGED the
hardest part: a popper cannot just `delete` a node, because another thread may
still be dereferencing it (use-after-free), and the freed address may be reused
(ABA). We deferred every free to the destructor. That leaks memory for the whole
run -- fine for a demo, unacceptable in a service that runs for months.

This lesson fixes it for real. HAZARD POINTERS (Maged Michael, 2004) are the
canonical solution and a top-tier interview topic at Headlands, Quantbox, HRT.

The idea: before a thread dereferences a shared node, it PUBLISHES that pointer
in a single-writer/multi-reader slot it owns -- its "hazard pointer". A node is
safe to free only if NO thread currently has it published. So reclamation
becomes: don't free immediately; RETIRE the node onto a private list; when that
list grows, SCAN every thread's hazard pointer and free only the retired nodes
that nobody is protecting. The others wait for the next scan.

The protect-then-validate dance is the crux:
    1. read head
    2. publish head into my hazard slot        (seq_cst store)
    3. re-read head; if it changed, GOTO 1     (my publish may have raced a pop)
    4. now head is safely protected -- dereference it
The re-read closes the race window: either I publish before a retiring thread's
scan (so it sees my hazard and spares the node), or the node was already being
removed (so my re-read sees a different head and I retry). There is no gap.

The alternative, EPOCH-BASED RECLAMATION (EBR, used by Linux RCU and Crossbeam):
each op enters a global epoch; retired nodes are tagged with the epoch they were
retired in; a node is freed once every thread has advanced past that epoch. EBR
is faster (no per-access store) but a single stalled thread pins memory forever;
hazard pointers bound the garbage but cost a store + fence per access. Interviews
love the trade-off: HP = bounded memory, per-access cost; EBR = cheap reads,
unbounded memory under a stall.

What you will be able to do after this lesson:
    - Implement hazard-pointer protection with the protect-then-validate loop.
    - Free reclaimed nodes safely under CONCURRENT pop -- the thing Day 42 could
      not do -- and prove it under ThreadSanitizer.
    - Explain the HP vs EBR vs reference-counting trade-off precisely.

Interview checkpoints:
    - "Your lock-free stack use-after-frees under load. Fix it with hazard
       pointers -- walk me through the protect/retire/scan cycle."
    - "Compare hazard pointers, epoch-based reclamation, and refcounting."
    - "Why does the reader re-read the head after publishing its hazard pointer?"
*/


namespace curriculum {

// --- A tiny hazard-pointer domain: a lock-free list of single-slot records ----
// One record per participating thread. Records are never freed (leaked at exit),
// which is standard for hazard-pointer domains -- there are O(threads) of them.
struct HPRecord {
    std::atomic<void*> hazard{nullptr};   // the protected pointer (or null)
    std::atomic<bool> active{false};      // is this record owned by a thread?
    std::atomic<HPRecord*> next{nullptr}; // intrusive list link
};

class HazardDomain {
public:
    // Acquire a record for the calling thread (reuse a free one or append).
    HPRecord* acquire() {
        for (HPRecord* p = head_.load(std::memory_order_acquire); p;
             p = p->next.load(std::memory_order_acquire)) {
            bool expected = false;
            if (!p->active.load(std::memory_order_relaxed) &&
                p->active.compare_exchange_strong(expected, true)) {
                return p;
            }
        }
        HPRecord* rec = new HPRecord();
        rec->active.store(true, std::memory_order_relaxed);
        HPRecord* old = head_.load(std::memory_order_relaxed);
        do {
            rec->next.store(old, std::memory_order_relaxed);
        } while (!head_.compare_exchange_weak(old, rec,
                     std::memory_order_release, std::memory_order_relaxed));
        return rec;
    }

    void release(HPRecord* rec) {
        rec->hazard.store(nullptr, std::memory_order_release);
        rec->active.store(false, std::memory_order_release);
    }

    // Snapshot every currently-published hazard pointer.
    void collect(std::unordered_set<void*>& out) const {
        for (HPRecord* p = head_.load(std::memory_order_acquire); p;
             p = p->next.load(std::memory_order_acquire)) {
            if (void* h = p->hazard.load(std::memory_order_seq_cst)) out.insert(h);
        }
    }

    ~HazardDomain() {
        HPRecord* p = head_.load(std::memory_order_relaxed);
        while (p) { HPRecord* nx = p->next.load(std::memory_order_relaxed); delete p; p = nx; }
    }

private:
    std::atomic<HPRecord*> head_{nullptr};
};

// One shared domain for this file's stack.
inline HazardDomain& domain() {
    static HazardDomain d;
    return d;
}

// --- A Treiber stack with hazard-pointer reclamation --------------------------
// Unlike Day 42, pop() is safe under many concurrent poppers AND frees nodes
// during the run (bounded garbage), not just at destruction.
template <class T>
class HPStack {
public:
    HPStack() = default;
    HPStack(const HPStack&) = delete;
    HPStack& operator=(const HPStack&) = delete;

    void push(T value) {
        Node* n = new Node(std::move(value));
        n->next = head_.load(std::memory_order_relaxed);
        while (!head_.compare_exchange_weak(n->next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {
        }
    }

    std::optional<T> pop() {
        HPRecord* rec = my_record();
        Node* old;
        while (true) {
            old = head_.load(std::memory_order_acquire);
            if (old == nullptr) {
                rec->hazard.store(nullptr, std::memory_order_release);
                return std::nullopt;
            }
            // Publish `old` as hazardous, then re-validate that head is still
            // `old`. seq_cst so this store is ordered before the re-read against
            // any retiring thread's seq_cst hazard scan -- no reclamation gap.
            rec->hazard.store(old, std::memory_order_seq_cst);
            if (head_.load(std::memory_order_seq_cst) != old) continue;  // raced; retry
            // `old` is protected; try to unlink it.
            if (head_.compare_exchange_strong(old, old->next,
                    std::memory_order_seq_cst, std::memory_order_acquire)) {
                break;  // we exclusively own `old` now
            }
            // CAS failed (someone else popped/pushed); loop and re-protect.
        }
        // We popped `old`. It is unlinked and only we will retire it, so we can
        // drop our hazard and read the value safely.
        rec->hazard.store(nullptr, std::memory_order_release);
        T value = std::move(old->value);
        retire(old);
        return value;
    }

    ~HPStack() {
        // Single-threaded at destruction: drain the live list and any node still
        // sitting on this thread's retire list.
        Node* p = head_.load(std::memory_order_relaxed);
        while (p) { Node* nx = p->next; delete p; p = nx; }
        for (Node* n : retired()) delete n;
        retired().clear();
    }

private:
    struct Node {
        T value;
        Node* next{nullptr};
        explicit Node(T v) : value(std::move(v)) {}
    };

    static HPRecord* my_record() {
        thread_local HPRecord* rec = domain().acquire();
        return rec;
    }
    // Per-thread retire list (per element type T).
    static std::vector<Node*>& retired() {
        thread_local std::vector<Node*> r;
        return r;
    }

    void retire(Node* n) {
        std::vector<Node*>& r = retired();
        r.push_back(n);
        if (r.size() >= kScanThreshold) scan();
    }

    // Free every retired node that no thread currently protects.
    void scan() {
        std::unordered_set<void*> hazards;
        domain().collect(hazards);
        std::vector<Node*>& r = retired();
        std::vector<Node*> keep;
        keep.reserve(r.size());
        for (Node* n : r) {
            if (hazards.count(n)) keep.push_back(n);  // still protected; try later
            else delete n;                            // safe: nobody holds it
        }
        r.swap(keep);
    }

    static constexpr std::size_t kScanThreshold = 64;
    std::atomic<Node*> head_{nullptr};
};

// --- Demo: MANY producers AND many consumers, with real reclamation -----------
// This is the workload Day 42 refused to run (concurrent pop + delete). Hazard
// pointers make it safe: every value is popped exactly once, and freed memory is
// never touched. Run it under `-fsanitize=thread` to confirm zero races.
void demo_concurrent_pop_with_reclamation() {
    std::cout << "Demo: 4 producers + 4 consumers, hazard-pointer reclamation\n";
    HPStack<int> stack;
    constexpr int kProducers = 4, kConsumers = 4, kPer = 4000;
    const int total = kProducers * kPer;

    std::vector<std::atomic<int>> seen(total);   // seen[v] must end at exactly 1
    for (auto& s : seen) s.store(0, std::memory_order_relaxed);
    std::atomic<int> popped{0};
    std::atomic<int> producers_done{0};

    std::vector<std::thread> threads;
    for (int p = 0; p < kProducers; ++p) {
        threads.emplace_back([&, p] {
            for (int i = 0; i < kPer; ++i) stack.push(p * kPer + i);
            producers_done.fetch_add(1, std::memory_order_release);
        });
    }
    for (int c = 0; c < kConsumers; ++c) {
        threads.emplace_back([&] {
            for (;;) {
                if (auto v = stack.pop()) {
                    seen[*v].fetch_add(1, std::memory_order_relaxed);
                    popped.fetch_add(1, std::memory_order_relaxed);
                } else if (producers_done.load(std::memory_order_acquire) == kProducers) {
                    // producers done and we saw empty -> drain the remainder, stop
                    bool more = false;
                    while (auto v = stack.pop()) {
                        seen[*v].fetch_add(1, std::memory_order_relaxed);
                        popped.fetch_add(1, std::memory_order_relaxed);
                        more = true;
                    }
                    if (!more) break;
                }
            }
        });
    }
    for (auto& t : threads) t.join();

    int wrong = 0;
    for (auto& s : seen) if (s.load() != 1) ++wrong;
    std::cout << "  popped " << popped.load() << " of " << total
              << ", values seen-exactly-once wrong=" << wrong << " -> "
              << (popped.load() == total && wrong == 0
                      ? "OK: concurrent pop safe, every item once, memory reclaimed\n"
                      : "MISMATCH\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45b: Safe Memory Reclamation -- Hazard Pointers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_concurrent_pop_with_reclamation();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. You cannot delete a node in a lock-free pop under contention -- a\n"
        "     concurrent reader may still hold it (use-after-free) and the address\n"
        "     can be recycled (ABA). Reclamation is the hard part, not the CAS.\n"
        "  2. Hazard pointers: publish a pointer before dereferencing it, then\n"
        "     RE-READ head to close the race. Retire (don't free) on pop; a scan\n"
        "     frees only retired nodes no hazard pointer protects.\n"
        "  3. The protect-then-validate re-read is essential: it guarantees either\n"
        "     the retiring thread sees your hazard, or you see the node was removed.\n"
        "  4. HP vs EBR vs refcount: HP bounds memory at a per-access store+fence;\n"
        "     epoch-based reclamation makes reads cheap but a stalled thread pins\n"
        "     memory forever; atomic refcounting is simplest but slowest (a write\n"
        "     to shared state on every read).\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Maged Michael, IEEE TPDS 2004 (PDF) — "Hazard Pointers: Safe Memory
//   Reclamation for Lock-Free Objects" — the canonical algorithm —
//   https://www.cs.otago.ac.nz/cosc440/readings/hazard-pointers.pdf
// - Michael & Alexandrescu, C/C++ Users Journal 2004 (PDF) — a hands-on C++
//   walkthrough of implementing hazard pointers —
//   https://erdani.org/publications/cuj-2004-12.pdf
// =============================================================================
