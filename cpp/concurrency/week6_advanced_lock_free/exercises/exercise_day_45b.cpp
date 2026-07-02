#include <atomic>
#include <cassert>
#include <cstdio>
#include <optional>
#include <thread>
#include <unordered_set>
#include <vector>

/*
Exercise -- Day 45b: Hazard-pointer reclamation for a Treiber stack
===================================================================

The hazard-pointer DOMAIN (record list, acquire, collect) is provided. Your job
is the two learning-critical pieces in HPStack: the protect-then-validate loop
in pop(), and the free decision in scan(). Study content/day_45b first.

Fill in the two `// TODO(you)` blocks so tests() passes:
  - pop(): read head; publish it to your hazard slot (seq_cst store); RE-READ
    head and retry if it changed; then CAS head to head->next; on success break.
  - scan(): free a retired node only if NO hazard pointer currently protects it;
    otherwise keep it for a later scan.

Quiz:
Q1: Why must pop() re-read head AFTER publishing the hazard pointer?
A1: to close the race with a retiring thread's scan -- either the retirer sees
    your hazard (spares the node) or you see head changed (retry). No gap.
Q2: Why retire() instead of delete in pop()?
A2: another thread may still hold the node in its hazard slot; freeing now is a
    use-after-free. scan() frees it once no hazard protects it.
Q3: HP vs epoch-based reclamation -- the one-line trade-off?
A3: HP bounds memory at a per-access store+fence; EBR makes reads cheap but a
    stalled thread pins memory forever.
*/

namespace curriculum {

struct HPRecord {
    std::atomic<void*> hazard{nullptr};
    std::atomic<bool> active{false};
    std::atomic<HPRecord*> next{nullptr};
};

class HazardDomain {
public:
    HPRecord* acquire() {
        for (HPRecord* p = head_.load(std::memory_order_acquire); p;
             p = p->next.load(std::memory_order_acquire)) {
            bool e = false;
            if (!p->active.load(std::memory_order_relaxed) &&
                p->active.compare_exchange_strong(e, true)) return p;
        }
        HPRecord* rec = new HPRecord();
        rec->active.store(true, std::memory_order_relaxed);
        HPRecord* old = head_.load(std::memory_order_relaxed);
        do { rec->next.store(old, std::memory_order_relaxed); }
        while (!head_.compare_exchange_weak(old, rec,
                   std::memory_order_release, std::memory_order_relaxed));
        return rec;
    }
    void collect(std::unordered_set<void*>& out) const {
        for (HPRecord* p = head_.load(std::memory_order_acquire); p;
             p = p->next.load(std::memory_order_acquire))
            if (void* h = p->hazard.load(std::memory_order_seq_cst)) out.insert(h);
    }
    ~HazardDomain() {
        HPRecord* p = head_.load(std::memory_order_relaxed);
        while (p) { HPRecord* nx = p->next.load(std::memory_order_relaxed); delete p; p = nx; }
    }
private:
    std::atomic<HPRecord*> head_{nullptr};
};

inline HazardDomain& domain() { static HazardDomain d; return d; }

template <class T>
class HPStack {
public:
    void push(T value) {
        Node* n = new Node(std::move(value));
        n->next = head_.load(std::memory_order_relaxed);
        while (!head_.compare_exchange_weak(n->next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {}
    }

    std::optional<T> pop() {
        HPRecord* rec = my_record();
        Node* old = nullptr;
        // TODO(you): loop:
        //   old = head_.load(acquire); if null -> clear hazard, return nullopt;
        //   rec->hazard.store(old, seq_cst);
        //   if head_.load(seq_cst) != old -> continue;   // re-protect
        //   if head_.compare_exchange_strong(old, old->next, seq_cst, acquire) -> break;
        // Replace this stub:
        rec->hazard.store(nullptr, std::memory_order_release);
        return std::nullopt;

        // (unreachable in the stub; your real code falls through to here)
        rec->hazard.store(nullptr, std::memory_order_release);
        T value = std::move(old->value);
        retire(old);
        return value;
    }

    ~HPStack() {
        Node* p = head_.load(std::memory_order_relaxed);
        while (p) { Node* nx = p->next; delete p; p = nx; }
        for (Node* n : retired()) delete n;
        retired().clear();
    }

private:
    struct Node { T value; Node* next{nullptr}; explicit Node(T v) : value(std::move(v)) {} };
    static HPRecord* my_record() { thread_local HPRecord* rec = domain().acquire(); return rec; }
    static std::vector<Node*>& retired() { thread_local std::vector<Node*> r; return r; }
    void retire(Node* n) { auto& r = retired(); r.push_back(n); if (r.size() >= 64) scan(); }

    void scan() {
        std::unordered_set<void*> hz;
        domain().collect(hz);
        auto& r = retired();
        std::vector<Node*> keep;
        for (Node* n : r) {
            // TODO(you): if some hazard pointer protects n (hz.count(n)), keep it
            // for later; otherwise it is safe to delete n now.
            keep.push_back(n);  // stub: never frees (leaks). Fix this.
        }
        r.swap(keep);
    }

    std::atomic<Node*> head_{nullptr};
};

}  // namespace curriculum

static void tests() {
    using curriculum::HPStack;
    HPStack<int> s;
    assert(s.pop() == std::nullopt);
    s.push(1); s.push(2);
    assert(s.pop() == 2);            // fails fast until pop() is implemented
    assert(s.pop() == 1);
    assert(s.pop() == std::nullopt);

    HPStack<int> st;
    constexpr int P = 4, C = 4, K = 2000;
    const int total = P * K;
    std::vector<std::atomic<int>> seen(total);
    for (auto& x : seen) x.store(0);
    std::atomic<int> popped{0}, pdone{0};
    std::vector<std::thread> ts;
    for (int p = 0; p < P; ++p) ts.emplace_back([&, p] {
        for (int i = 0; i < K; ++i) st.push(p * K + i);
        pdone.fetch_add(1, std::memory_order_release);
    });
    for (int c = 0; c < C; ++c) ts.emplace_back([&] {
        for (;;) {
            if (auto v = st.pop()) { seen[*v].fetch_add(1); popped.fetch_add(1); }
            else if (pdone.load(std::memory_order_acquire) == P) {
                bool more = false;
                while (auto v = st.pop()) { seen[*v].fetch_add(1); popped.fetch_add(1); more = true; }
                if (!more) break;
            }
        }
    });
    for (auto& t : ts) t.join();
    assert(popped.load() == total);
    for (auto& x : seen) assert(x.load() == 1);
}

int main() { tests(); std::puts("All tests passed."); return 0; }
