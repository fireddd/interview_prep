#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <deque>
#include <mutex>
#include <optional>
#include <thread>
#include <vector>

/*
Solution - Day 28: Async Structural Patterns
============================================
Full working reference for exercise_day_28.cpp. The tests() body is identical to
the exercise; the stubs are implemented correctly here.
*/

namespace curriculum {

template <class T>
class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    bool push(T item) {
        std::unique_lock<std::mutex> lk(mu_);
        not_full_.wait(lk, [this] { return q_.size() < capacity_ || closed_; });
        if (closed_) return false;
        q_.push_back(std::move(item));
        if (q_.size() > max_observed_) max_observed_ = q_.size();
        lk.unlock();
        not_empty_.notify_one();
        return true;
    }

    std::optional<T> pop() {
        std::unique_lock<std::mutex> lk(mu_);
        not_empty_.wait(lk, [this] { return !q_.empty() || closed_; });
        if (q_.empty()) return std::nullopt;
        T item = std::move(q_.front());
        q_.pop_front();
        lk.unlock();
        not_full_.notify_one();
        return item;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            closed_ = true;
        }
        not_empty_.notify_all();
        not_full_.notify_all();
    }

    std::size_t max_observed() const {
        std::lock_guard<std::mutex> lk(mu_);
        return max_observed_;
    }

private:
    mutable std::mutex mu_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
    std::deque<T> q_;
    std::size_t capacity_;
    bool closed_ = false;
    std::size_t max_observed_ = 0;
};

inline long long pipeline_sum_of_squares(long long N, std::size_t cap,
                                         std::size_t& out_high_water) {
    BoundedQueue<long long> q1(cap);
    BoundedQueue<long long> q2(cap);
    long long sum = 0;

    std::thread stage1([&] {
        for (long long i = 1; i <= N; ++i) q1.push(i);
        q1.close();
    });
    std::thread stage2([&] {
        while (auto v = q1.pop()) q2.push(*v * *v);
        q2.close();
    });
    std::thread stage3([&] {
        while (auto v = q2.pop()) sum += *v;
    });

    stage1.join();
    stage2.join();
    stage3.join();

    out_high_water = q1.max_observed();
    if (q2.max_observed() > out_high_water) out_high_water = q2.max_observed();
    return sum;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        BoundedQueue<int> q(3);
        assert(q.push(1));
        assert(q.push(2));
        auto a = q.pop();
        assert(a && *a == 1);
        auto b = q.pop();
        assert(b && *b == 2);
        q.close();
        assert(!q.push(9));
        assert(q.pop() == std::nullopt);
    }

    {
        const long long N = 2000;
        const std::size_t cap = 8;
        std::size_t hw = 999;
        long long sum = pipeline_sum_of_squares(N, cap, hw);
        const long long expected = N * (N + 1) * (2 * N + 1) / 6;
        assert(sum == expected);
        assert(hw <= cap);
    }

    {
        BoundedQueue<int> q(1);
        const int kItems = 100;
        int consumed = 0;
        std::thread prod([&] {
            for (int i = 0; i < kItems; ++i) q.push(i);
            q.close();
        });
        std::thread cons([&] {
            while (auto v = q.pop()) { (void)*v; ++consumed; }
        });
        prod.join();
        cons.join();
        assert(consumed == kItems);
        assert(q.max_observed() <= 1);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
