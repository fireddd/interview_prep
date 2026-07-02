#include <cassert>
#include <coroutine>
#include <cstdio>
#include <exception>
#include <utility>
#include <vector>

/*
Exercise -- Day 24: Cooperative Concurrency with C++20 Coroutines
=================================================================

You are given a WORKING generator promise_type and RAII wrapper. Your job is to
write the parts a coroutine user actually writes: the consume primitive
(move_next) that resumes the coroutine frame, and three co_yield-based coroutine
bodies. Everything you implement is marked TODO(you). The tests below FAIL until
all stubs are correct.

A coroutine is a function that pauses at co_await / co_yield / co_return and can
be resumed later; its state lives in a heap-allocated coroutine frame reached via
a std::coroutine_handle. co_yield v calls promise.yield_value(v), which stashes v
and suspends. handle.resume() runs the body to the next suspension point;
handle.done() reports whether the body has finished.

Quiz (answer before you code):
  Q1: What three keywords, appearing in a function body, turn it into a coroutine?
  A1: co_await, co_yield, and co_return. Any one of them is sufficient.

  Q2: Where does a coroutine's local state live across a suspension, and why can
      it not stay on the stack like a normal function's locals?
  A2: In a heap-allocated coroutine frame. The stack unwinds back to the caller
      when the coroutine suspends, so locals cannot live there; the frame keeps
      them (plus the promise and a resume pointer) alive until destroy().

  Q3: A generator with initial_suspend() returning suspend_always is "lazy."
      What does that mean for when the body first executes?
  A3: The body does not run at creation; it runs only on the first resume(). So
      the first value is produced when the consumer first pulls, not before.

  Q4: Cooperative vs preemptive scheduling: why does a coroutine's own local
      state need no mutex between its suspension points?
  A4: A coroutine yields control only at explicit co_await/co_yield points; the
      kernel never preempts it mid-statement. Between suspension points it runs
      atomically with respect to other coroutines on the same thread, so there
      is no interleaving to race against.

  Q5: Who owns the coroutine frame, and what happens if you never destroy it?
  A5: The wrapper object (here Generator) owns it via the handle and calls
      handle.destroy() in its destructor. Forgetting to destroy leaks the frame.
*/


namespace curriculum {

// ---- Provided, correct: the generator machinery. Do not change this. --------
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

    // TODO(you): the consume primitive.
    // Resume the coroutine exactly once. Return true if, after resuming, a new
    // value is available (the coroutine yielded again); return false if the
    // coroutine has finished. Guard against a null/finished handle first, and if
    // the body finished with a captured exception, rethrow it.
    // Steps: if (!handle_ || handle_.done()) return false; resume(); if done()
    //        rethrow any promise().exception_ and return false; else return true.
    bool move_next() {
        // TODO(you): replace this stub.
        return false;   // wrong: pretends every generator is immediately empty
    }

private:
    handle_t handle_;
};

// ---- TODO(you): write these coroutine bodies using co_yield. ----------------

// Yield the integers start, start+1, ..., stop-1 (a half-open range).
// The stub below is a valid but EMPTY coroutine (it yields nothing), so the
// tests see an empty sequence and fail until you add the co_yield loop.
Generator<int> range(int start, int stop) {
    (void)start;
    (void)stop;
    // TODO(you): for (int i = start; i < stop; ++i) co_yield i;
    co_return;
}

// Yield the first n Fibonacci numbers: 0, 1, 1, 2, 3, 5, ...  (n >= 0).
Generator<long long> fibonacci(int n) {
    (void)n;
    // TODO(you): keep a,b = 0,1; loop n times, co_yield a, then advance.
    co_return;
}

// Yield only the first k values produced by src (generator composition).
// Pull from src with src.move_next()/src.value() and re-yield each value.
Generator<int> take(Generator<int> src, int k) {
    (void)src;
    (void)k;
    // TODO(you): for (int i = 0; i < k && src.move_next(); ++i) co_yield src.value();
    co_return;
}

// Consume an entire generator and return the sum of its values.
// Drive it with move_next()/value(). Return the running total.
long long sum_all(Generator<long long> g) {
    (void)g;
    // TODO(you): long long s = 0; while (g.move_next()) s += g.value(); return s;
    return -1;   // wrong sentinel
}

}  // namespace curriculum


// ---- Tests: fail (assert or wrong value) until every stub is correct. --------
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

    // range produces the half-open interval.
    assert((collect(range(1, 6)) == std::vector<int>{1, 2, 3, 4, 5}));
    assert(collect(range(0, 0)).empty());        // empty range yields nothing

    // fibonacci yields the first n values.
    assert((collect_ll(fibonacci(8)) ==
            std::vector<long long>{0, 1, 1, 2, 3, 5, 8, 13}));
    assert(collect_ll(fibonacci(0)).empty());    // n == 0 yields nothing

    // take composes generators lazily: first 3 of range(10, 100).
    assert((collect(take(range(10, 100), 3)) == std::vector<int>{10, 11, 12}));

    // sum_all consumes a whole generator.
    assert(sum_all(fibonacci(10)) == 88);        // 0+1+1+2+3+5+8+13+21+34
    assert(sum_all(fibonacci(1)) == 0);          // just the leading 0
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
