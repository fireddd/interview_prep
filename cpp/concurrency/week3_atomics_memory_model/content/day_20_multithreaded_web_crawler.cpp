#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <iostream>
#include <mutex>
#include <queue>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

/*
Day 20: Multithreaded Web Crawler (LeetCode 1242, fully simulated)
=================================================================

LeetCode 1242 asks: starting from a seed URL, crawl every page you can reach by
following links, but ONLY pages on the SAME host as the seed. "Host" is the
part between "http://" and the next "/": in "http://news.example.com/a" the host
is "news.example.com". Return every same-host URL reachable from the seed. The
twist that makes it a *concurrency* problem: you are given a thread-safe-ish
`fetch()` and asked to parallelize the crawl across N worker threads.

We simulate everything in memory -- no sockets, no DNS, no network. The "web" is
a fixed graph: `std::unordered_map<std::string, std::vector<std::string>>`
mapping a URL to the list of URLs it links to. `fetch(url)` is just a map lookup
(with an optional tiny spin to imitate I/O latency). This keeps the lesson about
the *coordination*, which is the entire point, and makes results reproducible.

Three ideas do all the work, and every one of them is a classic interview trap:

  1. Same-host filter. Parse the host out of each URL and skip links whose host
     differs from the seed's. Pure string work -- but you must apply it to every
     discovered link before enqueuing.

  2. The shared VISITED set, and why "check then insert" must be ONE atomic step.
     Many workers pull URLs and discover the same neighbor at the same time. The
     visited set (a `std::unordered_set<std::string>` guarded by a `std::mutex`)
     dedupes them. The bug that ends careers: checking "is it visited?" under the
     lock, releasing the lock, then later inserting under the lock. Between the
     two, a second thread runs the same check, also sees "not visited", and both
     enqueue the URL -> double work, and with cycles, an infinite loop. The fix
     is a test-and-set: `visited.insert(url).second` performs the membership test
     AND the insert in a single critical section. `.second` is `true` exactly
     when this call was the first to add the key -- i.e. this thread *won* the
     right to crawl it.

  3. Termination. This is the genuinely hard part of a parallel BFS. A naive
     "stop when the frontier queue is empty" is WRONG: the queue can be
     momentarily empty while a worker is mid-`fetch()`, about to push five more
     URLs. Stop there and you miss most of the graph. The fix is an
     "outstanding work" counter: how many URLs are queued OR currently being
     processed. The crawl is finished only when the frontier is empty AND the
     outstanding count is zero. Workers block on a `std::condition_variable`
     waiting for work; we flip a `done` flag and wake everyone only when
     outstanding hits zero.

The reward for getting all three right: the result is DETERMINISTIC. No matter
how many threads you run or how the scheduler interleaves them, you get exactly
the set of same-host URLs reachable from the seed -- identical to a plain
single-threaded BFS, which we keep as an oracle and compare against.

What you will be able to do after this lesson:
    - Extract a host from an "http://host/path" URL and filter links by it.
    - Explain why "check visited, then insert" must be a single locked step,
      and reproduce the double-enqueue bug deterministically.
    - Detect termination of a parallel BFS using an outstanding-work counter,
      and say precisely why "queue empty" alone is not enough.
    - Build a join-clean worker pool over a mutex + condition_variable and prove
      its output matches a single-threaded reference regardless of thread count.

Interview checkpoints:
    - "Parallelize LeetCode 1242. How do you dedupe URLs across threads?"
      (test-and-set on the visited set under one lock)
    - "Your crawler sometimes returns too few pages. Why?"
      (stopped on an empty frontier while a fetch was still in flight)
    - "How do the workers know when to exit, and how do you avoid a deadlock or
      a busy-wait?" (outstanding counter + condition_variable, done flag)
*/


namespace curriculum {

// The simulated web: URL -> list of outgoing links.
using Graph = std::unordered_map<std::string, std::vector<std::string>>;

// --- Host extraction (the LeetCode-1242 same-host rule) ----------------------
// "http://news.example.com/a/b" -> "news.example.com".
// A leading "http://" is stripped; the host is everything up to the next '/'.
std::string host_of(const std::string& url) {
    std::size_t start = 0;
    static const std::string kScheme = "http://";
    if (url.size() >= kScheme.size() &&
        url.compare(0, kScheme.size(), kScheme) == 0) {
        start = kScheme.size();
    }
    std::size_t slash = url.find('/', start);
    if (slash == std::string::npos) return url.substr(start);
    return url.substr(start, slash - start);
}

// --- fetch(): the fake "network" -----------------------------------------------
// A real crawler blocks here on socket I/O for milliseconds; that is exactly why
// we must NOT hold the shared lock across a fetch. We add a tiny spin so the
// simulation has *some* work outside the lock (helps threads actually overlap),
// but correctness never depends on it.
std::vector<std::string> fetch(const Graph& graph, const std::string& url) {
    static std::atomic<int> sink{0};
    int acc = 0;
    for (int i = 0; i < 128; ++i) acc += i;          // stand-in for I/O latency
    sink.fetch_add(acc, std::memory_order_relaxed);  // keep the loop from being elided
    auto it = graph.find(url);
    if (it == graph.end()) return {};
    return it->second;
}

// --- The oracle: a plain single-threaded BFS with the same-host filter --------
// Whatever the parallel crawler returns MUST equal this, exactly.
std::unordered_set<std::string> reference_bfs(const Graph& graph,
                                              const std::string& seed) {
    const std::string host = host_of(seed);
    std::unordered_set<std::string> visited{seed};
    std::queue<std::string> frontier;
    frontier.push(seed);
    while (!frontier.empty()) {
        std::string url = std::move(frontier.front());
        frontier.pop();
        for (const std::string& link : fetch(graph, url)) {
            if (host_of(link) != host) continue;                 // same-host filter
            if (visited.insert(link).second) frontier.push(link); // test-and-set
        }
    }
    return visited;
}

// --- The parallel crawler -----------------------------------------------------
// Shared state and its protecting primitive (state every invariant explicitly):
//   frontier_    : URLs discovered but not yet processed.        [guarded by mu_]
//   visited_     : URLs ever enqueued (dedup set).               [guarded by mu_]
//   outstanding_ : URLs queued OR currently being fetched.       [guarded by mu_]
//   all_done_    : set once outstanding_ hits 0; means "exit".   [guarded by mu_]
//   graph_,host_ : read-only after construction/seeding.         [no lock needed]
// One mutex guards the whole coordination state, so there is no lock-ordering
// question and "check + insert" is trivially atomic.
class ParallelCrawler {
public:
    ParallelCrawler(const Graph& graph, int num_threads)
        : graph_(graph), num_threads_(num_threads < 1 ? 1 : num_threads) {}

    std::unordered_set<std::string> crawl(const std::string& seed) {
        host_ = host_of(seed);
        {
            std::scoped_lock lock(mu_);
            visited_.insert(seed);   // the seed is always same-host with itself
            frontier_.push(seed);
            outstanding_ = 1;        // the seed is one unit of outstanding work
            all_done_ = false;
        }
        std::vector<std::thread> workers;
        for (int i = 0; i < num_threads_; ++i)
            workers.emplace_back([this] { worker(); });
        for (auto& t : workers) t.join();   // join-clean: no detached threads
        // After every worker has joined, no other thread touches visited_, so
        // reading it here is safe without the lock.
        return visited_;
    }

private:
    void worker() {
        while (true) {
            std::string url;
            {
                std::unique_lock<std::mutex> lock(mu_);
                // Block until there is work OR the whole crawl is finished. This
                // is what makes "frontier momentarily empty" safe: an idle worker
                // WAITS, it does not exit -- another worker may still push URLs.
                cv_.wait(lock, [this] { return !frontier_.empty() || all_done_; });
                if (all_done_ && frontier_.empty()) return;  // clean exit
                url = std::move(frontier_.front());
                frontier_.pop();
                // NOTE: we do NOT decrement outstanding_ yet. This URL is still
                // "in flight" -- we are about to fetch it. Decrementing now would
                // let the count hit zero and declare victory while we still have
                // links to discover.
            }

            // Fetch OUTSIDE the lock. Real fetch() blocks on the network; holding
            // mu_ here would serialize the crawl down to one thread.
            std::vector<std::string> links = fetch(graph_, url);

            {
                std::unique_lock<std::mutex> lock(mu_);
                for (const std::string& link : links) {
                    if (host_of(link) != host_) continue;   // same-host filter
                    // TEST-AND-SET, one atomic step under mu_: insert returns
                    // .second == true only for the FIRST thread to add `link`.
                    // That thread -- and only that thread -- enqueues it. Splitting
                    // this into a separate "count()" check and a later "insert()"
                    // would let two threads both enqueue `link`.
                    if (visited_.insert(link).second) {
                        frontier_.push(link);
                        ++outstanding_;   // new outstanding work
                    }
                }
                // We are now truly done with `url`.
                --outstanding_;
                if (outstanding_ == 0) all_done_ = true;   // frontier drained AND
                                                           // nothing in flight
                // Wake workers: either to pick up newly pushed URLs, or (if
                // all_done_) to observe the exit condition and return.
                cv_.notify_all();
            }
        }
    }

    const Graph& graph_;
    int num_threads_;
    std::string host_;

    std::mutex mu_;
    std::condition_variable cv_;
    std::queue<std::string> frontier_;
    std::unordered_set<std::string> visited_;
    int outstanding_ = 0;
    bool all_done_ = false;
};

// --- Sample graphs ------------------------------------------------------------
// Small graph: a same-host site with a cycle (d -> home) plus off-host links
// that the filter must drop.
Graph build_small_graph() {
    return {
        {"http://news.example.com/home", {"http://news.example.com/a",
                                          "http://news.example.com/b",
                                          "http://other.com/ads"}},
        {"http://news.example.com/a",    {"http://news.example.com/b",
                                          "http://news.example.com/c"}},
        {"http://news.example.com/b",    {"http://news.example.com/d"}},
        {"http://news.example.com/c",    {"http://other.com/tracker"}},
        {"http://news.example.com/d",    {"http://news.example.com/home"}},  // cycle
    };
}

// Bigger graph so multiple threads have real, overlapping work to fight over.
// Node i links to i+1, 2i+1, 2i+2 (all on host h.com) plus one off-host link.
// Node 0 reaches every node via the i+1 chain, so all n are same-host reachable.
Graph build_large_graph(int n) {
    Graph g;
    for (int i = 0; i < n; ++i) {
        std::string u = "http://h.com/" + std::to_string(i);
        std::vector<std::string>& out = g[u];
        auto add = [&](int j) {
            if (j < n) out.push_back("http://h.com/" + std::to_string(j));
        };
        add(i + 1);
        add(2 * i + 1);
        add(2 * i + 2);
        out.push_back("http://evil.com/" + std::to_string(i));  // filtered out
    }
    return g;
}

// A tiny reusable spin barrier so a demo can force a specific interleaving
// deterministically (used only to make the visited-set bug reproducible).
struct SpinBarrier {
    std::atomic<int> arrived{0};
    const int n;
    explicit SpinBarrier(int n_) : n(n_) {}
    void arrive() {
        arrived.fetch_add(1, std::memory_order_acq_rel);
        while (arrived.load(std::memory_order_acquire) < n) { /* spin */ }
    }
};

// --- Demo 1: the same-host filter --------------------------------------------
void demo_same_host_filter() {
    std::cout << "Demo 1: extracting the host and applying the same-host filter\n";
    const std::string seed = "http://news.example.com/home";
    const std::string host = host_of(seed);
    std::cout << "  seed host = '" << host << "'\n";
    const std::vector<std::string> links = {
        "http://news.example.com/a",   // keep
        "http://news.example.com/b",   // keep
        "http://other.com/ads",        // drop (different host)
        "http://evil.com/x",           // drop
    };
    for (const std::string& link : links) {
        const bool keep = host_of(link) == host;
        std::cout << "  " << (keep ? "KEEP " : "DROP ") << link
                  << "   (host '" << host_of(link) << "')\n";
    }
}

// --- Demo 2: why "check visited, then insert" must be ONE atomic step ---------
// Failure, then fix. K workers all try to claim the SAME url. Correct dedup lets
// exactly ONE of them win. We use two barriers to force the exact interleaving
// that breaks the two-phase version -- everyone checks before anyone inserts --
// so the bug reproduces every run instead of "sometimes".
void demo_visited_test_and_set_race() {
    std::cout << "Demo 2: check-then-insert must be atomic (test-and-set)\n";
    constexpr int K = 8;
    const std::string url = "http://h.com/hot";

    // --- BROKEN: membership check and insert live in SEPARATE lock regions ----
    {
        std::unordered_set<std::string> visited;
        std::mutex mu;
        std::atomic<int> claims{0};
        SpinBarrier all_arrived(K), all_checked(K);
        auto racer = [&] {
            all_arrived.arrive();
            bool seen;
            { std::scoped_lock l(mu); seen = visited.count(url) != 0; }  // phase 1: check
            all_checked.arrive();  // force EVERY check to finish before ANY insert
            if (!seen) {
                std::scoped_lock l(mu);                                  // phase 2: insert
                visited.insert(url);
                claims.fetch_add(1, std::memory_order_relaxed);
            }
        };
        std::vector<std::thread> ts;
        for (int i = 0; i < K; ++i) ts.emplace_back(racer);
        for (auto& t : ts) t.join();
        std::cout << "  BROKEN two-phase: claims=" << claims.load()
                  << " (want 1) -> "
                  << (claims.load() == 1 ? "ok" : "DOUBLE WORK, url enqueued "
                                                  "many times") << "\n";
    }

    // --- FIXED: a single test-and-set. .second is true for exactly one thread --
    {
        std::unordered_set<std::string> visited;
        std::mutex mu;
        std::atomic<int> claims{0};
        SpinBarrier all_arrived(K);
        auto racer = [&] {
            all_arrived.arrive();
            std::scoped_lock l(mu);
            if (visited.insert(url).second)                 // check + insert = one step
                claims.fetch_add(1, std::memory_order_relaxed);
        };
        std::vector<std::thread> ts;
        for (int i = 0; i < K; ++i) ts.emplace_back(racer);
        for (auto& t : ts) t.join();
        std::cout << "  FIXED  test-and-set: claims=" << claims.load()
                  << " (want 1) -> " << (claims.load() == 1 ? "OK" : "BUG") << "\n";
    }
}

// --- Demo 3: why termination cannot be "stop when the queue is empty" ---------
void demo_termination_explained() {
    std::cout << "Demo 3: detecting completion with tasks still in flight\n";
    std::cout <<
        "  Naive rule 'exit when frontier is empty' loses pages:\n"
        "    T1 pops the last queued URL  -> frontier is now EMPTY\n"
        "    T2 checks the rule, sees empty, and EXITS\n"
        "    T1's fetch returns 5 new same-host links it is about to push\n"
        "    -> those 5 pages (and their subtrees) are never crawled.\n"
        "  Correct rule uses an outstanding-work counter:\n"
        "    outstanding_ = (URLs in frontier) + (URLs being fetched right now)\n"
        "    A popped-but-not-finished URL still counts. We only declare 'done'\n"
        "    when outstanding_ == 0, and workers WAIT (not exit) on an empty\n"
        "    frontier via a condition_variable until that flag flips.\n";
}

// --- Demo 4: the parallel crawler matches the single-threaded oracle ----------
// Run the crawler at several thread counts; the result must equal reference_bfs
// every time. Determinism regardless of interleaving is the whole payoff.
void demo_parallel_crawl() {
    std::cout << "Demo 4: parallel result == single-threaded BFS, for any thread count\n";

    struct Case { const char* name; Graph graph; std::string seed; };
    std::vector<Case> cases;
    cases.push_back({"small", build_small_graph(), "http://news.example.com/home"});
    cases.push_back({"large", build_large_graph(500), "http://h.com/0"});

    for (const Case& c : cases) {
        const std::unordered_set<std::string> expected =
            reference_bfs(c.graph, c.seed);
        std::cout << "  graph '" << c.name << "': expected "
                  << expected.size() << " same-host URLs\n";
        for (int threads : {1, 2, 4, 8}) {
            ParallelCrawler crawler(c.graph, threads);
            const std::unordered_set<std::string> got = crawler.crawl(c.seed);
            const bool ok = (got == expected);
            std::cout << "    threads=" << threads << "  actual=" << got.size()
                      << "  -> " << (ok ? "OK (matches reference)"
                                        : "MISMATCH") << "\n";
        }
    }
}

}  // namespace curriculum


int main() {
    std::cout << "Day 20: Multithreaded Web Crawler (LeetCode 1242, simulated)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_same_host_filter();
    std::cout << '\n';
    curriculum::demo_visited_test_and_set_race();
    std::cout << '\n';
    curriculum::demo_termination_explained();
    std::cout << '\n';
    curriculum::demo_parallel_crawl();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Same-host filter = compare host_of(link) to host_of(seed); host is\n"
        "     the text between 'http://' and the next '/'.\n"
        "  2. Dedup across threads with a visited set + mutex, and make the check\n"
        "     and the insert ONE locked step: visited.insert(url).second is true\n"
        "     only for the thread that first claims url. Two separate lock regions\n"
        "     let two threads both enqueue it -> double work / infinite loop.\n"
        "  3. Termination is the hard part. 'Frontier empty' is NOT 'done' -- a\n"
        "     worker may be mid-fetch about to push more. Track outstanding work\n"
        "     (queued + in-flight); finish only when it reaches zero.\n"
        "  4. Idle workers WAIT on a condition_variable; they never exit on an\n"
        "     empty frontier. Flip a done flag when outstanding hits 0, notify\n"
        "     all, and join every thread -- no busy-wait, no detached threads.\n"
        "  5. Get all of the above right and the output is deterministic: it\n"
        "     equals a single-threaded BFS no matter the thread count.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable -- the wait/notify at the heart of
//   the work queue, and the predicate that guards against spurious wakeups
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - cppreference: std::atomic -- the shared "active workers" / visited counter
//   used to detect global termination without a lock
//   https://en.cppreference.com/w/cpp/atomic/atomic
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.9 -- advanced
//   thread management: thread pools and interruptible worker loops.
// =============================================================================
