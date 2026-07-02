#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Solution - Day 21: Thread-Safe Async Logger
===========================================

Reference implementation of the async logger. Producers call log(), which does
nothing but push a string and notify -- the whole slow write path lives on a
single background thread. shutdown() signals stop, lets the worker DRAIN the
queue, and only then joins, so no line is ever dropped. run() uses a swap-batch
drain (steal the whole queue under the lock, write it unlocked) to keep the
critical section tiny. Same tests() as the exercise; prints "All tests passed."
*/


namespace curriculum {

class AsyncLogger {
public:
    AsyncLogger() : worker_([this] { run(); }) {}

    AsyncLogger(const AsyncLogger&) = delete;
    AsyncLogger& operator=(const AsyncLogger&) = delete;

    ~AsyncLogger() { shutdown(); }

    void log(std::string msg) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            queue_.push_back(std::move(msg));
        }
        cv_.notify_one();
    }

    void shutdown() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            if (stopping_) return;  // idempotent.
            stopping_ = true;
        }
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

    std::vector<std::string> sink_copy() {
        std::lock_guard<std::mutex> lk(sink_mu_);
        return sink_;
    }

private:
    void run() {
        std::vector<std::string> batch;
        for (;;) {
            {
                std::unique_lock<std::mutex> lk(mu_);
                cv_.wait(lk, [this] { return stopping_ || !queue_.empty(); });
                batch.swap(queue_);                     // steal the queue, O(1).
                if (stopping_ && batch.empty()) return; // drained + stop -> exit.
            }  // release mu_ before the slow writes.
            for (std::string& line : batch) write_line(line);
            batch.clear();
        }
    }

    void write_line(const std::string& line) {
        std::lock_guard<std::mutex> lk(sink_mu_);
        sink_.push_back(line);
    }

    std::mutex mu_;
    std::condition_variable cv_;
    std::vector<std::string> queue_;
    bool stopping_ = false;

    std::mutex sink_mu_;
    std::vector<std::string> sink_;

    std::thread worker_;  // declared last.
};

}  // namespace curriculum


static void tests() {
    constexpr int kProducers = 8;
    constexpr int kPer = 500;

    curriculum::AsyncLogger logger;
    std::vector<std::thread> producers;
    for (int t = 0; t < kProducers; ++t) {
        producers.emplace_back([&logger, t] {
            for (int i = 0; i < kPer; ++i)
                logger.log("P" + std::to_string(t) + "#" + std::to_string(i));
        });
    }
    for (std::thread& th : producers) th.join();
    logger.shutdown();

    std::vector<std::string> sink = logger.sink_copy();

    assert(sink.size() == static_cast<std::size_t>(kProducers) * kPer);

    std::vector<int> next(kProducers, 0);
    for (const std::string& line : sink) {
        std::size_t hash = line.find('#');
        int producer = std::stoi(line.substr(1, hash - 1));
        int seq = std::stoi(line.substr(hash + 1));
        assert(seq == next[producer]);
        ++next[producer];
    }
    for (int t = 0; t < kProducers; ++t) assert(next[t] == kPer);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
