#include <cassert>
#include <coroutine>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

/*
Solution -- Day 24: Cooperative Concurrency with C++20 Coroutines
=================================================================

Reference implementation for exercise_day_24.cpp. The generator machinery is the
same; the four TODO(you) stubs are filled in:
  - Generator<T>::move_next  -- resume once, report whether a value is ready
  - range / fibonacci / take -- co_yield-based coroutine bodies
  - sum_all                  -- consume a generator to a total

Run it: every assertion holds and it prints "All tests passed."
*/


namespace curriculum {

template <class T>
class Generator {
public:
    struct promise_type {
        T current_value_{};
        std::exception_ptr exception_{};

        Generator get_return_object() {
            return Generator{
                std::coroutine_handle<promise_type>::from_promise(*this)};
        }
        std::suspend_always initial_suspend() noexcept { return {}; }
        std::suspend_always final_suspend() noexcept { return {}; }
        std::suspend_always yield_value(T value) {
            current_value_ = std::move(value);
            return {};
        }
        void return_void() noexcept {}
        void unhandled_exception() { exception_ = std::current_exception(); }
    };

    using handle_t = std::coroutine_handle<promise_type>;

    explicit Generator(handle_t h) : handle_(h) {}
    Generator(const Generator&) = delete;
    Generator& operator=(const Generator&) = delete;
    Generator(Generator&& o) noexcept : handle_(std::exchange(o.handle_, {})) {}
    Generator& operator=(Generator&& o) noexcept {
        if (this != &o) {
            if (handle_) handle_.destroy();
            handle_ = std::exchange(o.handle_, {});
        }
        return *this;
    }
    ~Generator() { if (handle_) handle_.destroy(); }

    const T& value() const { return handle_.promise().current_value_; }

    // Resume once; true if a fresh value is ready, false if the body finished.
    bool move_next() {
        if (!handle_ || handle_.done()) return false;
        handle_.resume();
        if (handle_.done()) {
            if (handle_.promise().exception_)
                std::rethrow_exception(handle_.promise().exception_);
            return false;
        }
        return true;
    }

private:
    handle_t handle_;
};

// Half-open integer range [start, stop).
Generator<int> range(int start, int stop) {
    for (int i = start; i < stop; ++i) co_yield i;
}

// First n Fibonacci numbers: 0, 1, 1, 2, 3, 5, ...
Generator<long long> fibonacci(int n) {
    long long a = 0, b = 1;
    for (int i = 0; i < n; ++i) {
        co_yield a;
        long long next = a + b;
        a = b;
        b = next;
    }
}

// First k values of src (generator composition).
Generator<int> take(Generator<int> src, int k) {
    for (int i = 0; i < k && src.move_next(); ++i) co_yield src.value();
}

// Sum every value a generator produces.
long long sum_all(Generator<long long> g) {
    long long s = 0;
    while (g.move_next()) s += g.value();
    return s;
}

}  // namespace curriculum


static std::vector<int> collect(curriculum::Generator<int> g) {
    std::vector<int> out;
    while (g.move_next()) out.push_back(g.value());
    return out;
}

static std::vector<long long> collect_ll(curriculum::Generator<long long> g) {
    std::vector<long long> out;
    while (g.move_next()) out.push_back(g.value());
    return out;
}

static void tests() {
    using namespace curriculum;

    assert((collect(range(1, 6)) == std::vector<int>{1, 2, 3, 4, 5}));
    assert(collect(range(0, 0)).empty());

    assert((collect_ll(fibonacci(8)) ==
            std::vector<long long>{0, 1, 1, 2, 3, 5, 8, 13}));
    assert(collect_ll(fibonacci(0)).empty());

    assert((collect(take(range(10, 100), 3)) == std::vector<int>{10, 11, 12}));

    assert(sum_all(fibonacci(10)) == 88);
    assert(sum_all(fibonacci(1)) == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
