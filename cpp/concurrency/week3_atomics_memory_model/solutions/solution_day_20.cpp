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
Solution - Day 20: Multithreaded Web Crawler (LeetCode 1242, simulated)
======================================================================

Reference implementation. The two pieces the exercise leaves as TODOs are:

  1. try_mark_visited(url): a single atomic test-and-set on the visited set.
     `visited_.insert(url).second` performs the membership test and the insert
     in one locked step; .second is true only for the first thread to add `url`,
     which is precisely the thread that earns the right to enqueue and crawl it.

  2. finish_url_and_maybe_signal_done(): decrement the outstanding-work counter
     (frontier size + URLs currently being fetched) and declare the crawl done
     only when it reaches zero. An empty frontier alone is NOT done -- a worker
     may be mid-fetch about to push more URLs.
*/


namespace curriculum {

using Graph = std::unordered_map<std::string, std::vector<std::string>>;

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

std::vector<std::string> fetch(const Graph& graph, const std::string& url) {
    auto it = graph.find(url);
    if (it == graph.end()) return {};
    return it->second;
}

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
    // SOLUTION 1: atomic test-and-set. Caller holds mu_. .second is true iff
    // this call was the first to insert `url`.
    bool try_mark_visited(const std::string& url) {
        return visited_.insert(url).second;
    }

    // SOLUTION 2: finish one URL. Decrement outstanding work; the crawl is done
    // only when the frontier is empty AND nothing is in flight (outstanding_==0).
    void finish_url_and_maybe_signal_done() {
        --outstanding_;
        if (outstanding_ == 0) all_done_ = true;
    }

    void worker() {
        while (true) {
            std::string url;
            {
                std::unique_lock<std::mutex> lock(mu_);
                cv_.wait(lock, [this] { return !frontier_.empty() || all_done_; });
                if (all_done_ && frontier_.empty()) return;
                url = std::move(frontier_.front());
                frontier_.pop();
            }

            std::vector<std::string> links = fetch(graph_, url);  // outside the lock

            {
                std::unique_lock<std::mutex> lock(mu_);
                for (const std::string& link : links) {
                    if (host_of(link) != host_) continue;          // same-host filter
                    if (try_mark_visited(link)) {
                        frontier_.push(link);
                        ++outstanding_;
                    }
                }
                finish_url_and_maybe_signal_done();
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
            assert(got.count("http://evil.com/0") == 0);
        }
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
