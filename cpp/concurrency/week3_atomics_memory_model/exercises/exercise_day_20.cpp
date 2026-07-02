#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <queue>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

/*
Exercise - Day 20: Multithreaded Web Crawler (LeetCode 1242, simulated)
======================================================================

Problem:
    Complete a parallel BFS web crawler over an in-memory link graph. Starting
    from a seed URL, visit every URL reachable by following links -- but ONLY
    URLs on the SAME host as the seed ("host" = the text between "http://" and
    the next '/'). N worker threads share one frontier queue and one visited
    set. Your job is to fill in the two hardest pieces:

      TODO 1: try_mark_visited(url) -- an ATOMIC test-and-set on the visited set.
      TODO 2: finish_url_and_maybe_signal_done() -- the termination bookkeeping.

    Everything else (graph, host filter, thread pool, fetch) is provided. The
    tests below compare your crawler's output, at several thread counts, against
    a single-threaded reference BFS. They FAIL until both stubs are correct.

Quiz:
Q1: Why must "check visited" and "insert into visited" be a single locked step?
A1: If you check under the lock, release it, then insert later under the lock,
    a second thread can run its check in the gap, also see "not visited", and
    both threads enqueue the same URL -- double work, and with a cycle in the
    graph, an unbounded/infinite crawl. `visited.insert(url).second` does the
    membership test and the insert atomically; `.second` is true for exactly
    the one thread that first claimed the URL.

Q2: Why is "stop when the frontier queue is empty" the wrong way to terminate?
A2: The queue can be momentarily empty while a worker is mid-fetch(), about to
    push newly discovered links. Exiting there drops those pages and their whole
    subtrees. Correct termination tracks OUTSTANDING work = (URLs queued) +
    (URLs currently being fetched); the crawl is done only when that count is 0.

Q3: How do you implement the same-host filter?
A3: Compare host_of(link) to host_of(seed). host_of strips a leading "http://"
    and returns everything up to the next '/'. Skip any link whose host differs.

Q4: Why fetch() OUTSIDE the lock, and why does an idle worker WAIT instead of
    returning when the frontier is empty?
A4: A real fetch blocks on the network; holding the shared mutex across it would
    serialize all workers into one. And an empty frontier is not "done" -- other
    workers may still push URLs -- so an idle worker waits on a condition_variable
    until either work arrives or the done flag is set.
*/


namespace curriculum {

using Graph = std::unordered_map<std::string, std::vector<std::string>>;

// Provided: host extraction. "http://news.example.com/a" -> "news.example.com".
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

// Provided: the fake "network" -- a map lookup standing in for slow I/O.
std::vector<std::string> fetch(const Graph& graph, const std::string& url) {
    auto it = graph.find(url);
    if (it == graph.end()) return {};
    return it->second;
}

// Provided: the single-threaded oracle your crawler must match exactly.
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
            if (host_of(link) != host) continue;
            if (visited.insert(link).second) frontier.push(link);
        }
    }
    return visited;
}

class ParallelCrawler {
public:
    ParallelCrawler(const Graph& graph, int num_threads)
        : graph_(graph), num_threads_(num_threads < 1 ? 1 : num_threads) {}

    std::unordered_set<std::string> crawl(const std::string& seed) {
        host_ = host_of(seed);
        {
            std::scoped_lock lock(mu_);
            visited_.insert(seed);
            frontier_.push(seed);
            outstanding_ = 1;
            all_done_ = false;
        }
        std::vector<std::thread> workers;
        for (int i = 0; i < num_threads_; ++i)
            workers.emplace_back([this] { worker(); });
        for (auto& t : workers) t.join();
        return visited_;
    }

private:
    // ---- TODO 1 ------------------------------------------------------------
    // Atomically test-and-set membership of `url` in visited_. Return true iff
    // `url` was NOT already present (i.e. THIS call is the first to claim it).
    // The caller already holds mu_, so this whole body is one atomic step.
    // MUST be a single operation: do NOT split it into a separate "is it in the
    // set?" check and a later insert, or two threads can both claim `url`.
    // Hint: std::unordered_set::insert returns a pair; its .second is exactly
    // the "was newly inserted" flag you want.
    bool try_mark_visited(const std::string& url) {
        // Stub: never claims anything, so nothing past the seed gets crawled and
        // the tests fail. Replace with a real test-and-set.
        (void)url;
        return false;  // TODO(you): return visited_.insert(url).second;
    }

    // ---- TODO 2 ------------------------------------------------------------
    // Called under mu_ once a worker has finished processing one URL (after it
    // has enqueued any newly discovered same-host links). Update the outstanding
    // -work counter and, if the whole crawl is now finished, set all_done_ so
    // every worker can exit. The crawl is finished exactly when the frontier is
    // empty AND no URL is still being processed -- i.e. outstanding_ == 0.
    void finish_url_and_maybe_signal_done() {
        // Stub: declares the crawl done after a SINGLE URL, ignoring in-flight
        // work -- so workers exit early and the result is incomplete. Fix it.
        all_done_ = true;  // TODO(you): --outstanding_; if (outstanding_ == 0) all_done_ = true;
    }
    // ------------------------------------------------------------------------

    void worker() {
        while (true) {
            std::string url;
            {
                std::unique_lock<std::mutex> lock(mu_);
                cv_.wait(lock, [this] { return !frontier_.empty() || all_done_; });
                if (all_done_ && frontier_.empty()) return;
                url = std::move(frontier_.front());
                frontier_.pop();
                // `url` is now in flight; outstanding_ still counts it.
            }

            std::vector<std::string> links = fetch(graph_, url);  // outside the lock

            {
                std::unique_lock<std::mutex> lock(mu_);
                for (const std::string& link : links) {
                    if (host_of(link) != host_) continue;          // same-host filter
                    if (try_mark_visited(link)) {                  // TODO 1
                        frontier_.push(link);
                        ++outstanding_;
                    }
                }
                finish_url_and_maybe_signal_done();                // TODO 2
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

// Provided test fixtures.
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
        out.push_back("http://evil.com/" + std::to_string(i));  // off-host
    }
    return g;
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Small graph: exactly the 5 same-host pages, at every thread count.
    {
        const Graph g = build_small_graph();
        const std::string seed = "http://news.example.com/home";
        const std::unordered_set<std::string> expected = reference_bfs(g, seed);
        assert(expected.size() == 5);
        for (int threads : {1, 2, 4, 8}) {
            ParallelCrawler crawler(g, threads);
            assert(crawler.crawl(seed) == expected);
        }
    }

    // Large graph: all n same-host nodes reachable, none of the off-host ones.
    {
        const int n = 400;
        const Graph g = build_large_graph(n);
        const std::string seed = "http://h.com/0";
        const std::unordered_set<std::string> expected = reference_bfs(g, seed);
        assert(static_cast<int>(expected.size()) == n);
        for (int threads : {1, 2, 4, 8}) {
            ParallelCrawler crawler(g, threads);
            const std::unordered_set<std::string> got = crawler.crawl(seed);
            assert(got == expected);
            assert(got.count("http://evil.com/0") == 0);  // filter kept off-host out
        }
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
