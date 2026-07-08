#include <coroutine>
#include <exception>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Day 24: Cooperative Concurrency with C++20 Coroutines
=====================================================

A *coroutine* is a function that can pause in the middle, hand control back to
its caller, and later be resumed exactly where it left off -- with all its local
variables intact. An ordinary function has one entry (the call) and one exit
(the return); a coroutine has one entry but many suspend/resume points. In C++20
a function becomes a coroutine simply by using one of three keywords in its body:
`co_await`, `co_yield`, or `co_return`. Those are the *suspension points*.

Where does the paused state live? When you call an ordinary function the compiler
puts its locals on the stack, and they vanish the instant it returns. A coroutine
cannot do that, because it needs its locals to survive across a suspension while
the stack unwinds back to the caller. So the compiler heap-allocates a *coroutine
frame*: a hidden object holding the coroutine's parameters, its locals, a resume
pointer (where to jump on the next resume), and a small user-defined object called
the *promise*. A `std::coroutine_handle<Promise>` is a thin, copyable pointer to
that frame; calling `handle.resume()` continues the coroutine, `handle.done()`
asks whether it has finished, and `handle.destroy()` frees the frame. You, the
library author, own that lifetime -- forget to destroy and you leak the frame.

The compiler does not know what a coroutine *means*; you tell it by writing a
`promise_type`. That type is a protocol: `get_return_object()` builds the thing
the caller receives, `initial_suspend()` decides whether the coroutine runs
eagerly or lazily on creation, `yield_value(v)` defines what `co_yield v` does,
`return_value(v)`/`return_void()` define `co_return`, `final_suspend()` runs after
the body ends, and `unhandled_exception()` catches anything that escaped. Get this
protocol right and the language wires your `co_yield`/`co_await` into calls on it.

The word *cooperative* is the whole point. An OS thread is *preemptively*
scheduled: the kernel can freeze it between any two machine instructions to run
something else, which is why shared data needs mutexes and atomics. A coroutine is
*cooperatively* scheduled: it only ever yields control at an explicit `co_await`
or `co_yield`. Between suspension points it runs to completion with no interleaving
and no data races on its own locals -- but if it never yields, nothing else on
that thread runs. This is the model behind async I/O runtimes and, in HFT, behind
single-thread event loops that multiplex thousands of in-flight requests without
paying for a thread (each with a large stack and a context-switch cost) per one.

What you will be able to do after this lesson:
    - Write a working generator<T> from scratch: promise_type, yield_value, an
      iterator, and begin()/end(), and iterate it with a range-for loop.
    - Explain the suspend/resume mental model and where the coroutine frame lives.
    - Drive coroutines by hand through a coroutine_handle to build a tiny
      cooperative scheduler that round-robins several coroutines on one thread.
    - Write a lazy Task<T> that composes with co_await, and read a custom awaiter
      (await_ready / await_suspend / await_resume).

Interview checkpoints:
    - "What makes a C++ function a coroutine, and where is its state stored?"
    - "Contrast cooperative scheduling with OS-thread preemption. Why does a
      coroutine's local state need no mutex between suspension points?"
    - "Walk me through what co_yield expands into -- which promise method runs?"
    - "What are the three methods of an awaiter and when is each called?"
    - "Your generator leaks. Who owns the coroutine frame and who destroys it?"
*/


namespace curriculum {

// ============================================================================
// A lazy generator<T>. A coroutine using co_yield returns one of these. Each
// co_yield produces the next value and suspends; the consumer pulls values one
// at a time, so an infinite sequence is fine -- we only compute what we read.
// ============================================================================
template <class T>
class Generator {
public:
    struct promise_type {
        T current_value_{};              // the most recently yielded value
        std::exception_ptr exception_{}; // captured if the body throws

        // Called once when the coroutine is created; returns the object the
        // caller (e.g. `auto g = range(...);`) actually holds.
        Generator get_return_object() {
            return Generator{
                std::coroutine_handle<promise_type>::from_promise(*this)};
        }
        // suspend_always => lazy: the body does NOT run until first resume.
        std::suspend_always initial_suspend() noexcept { return {}; }
        // suspend_always => the frame stays alive after the body ends so the
        // consumer can observe done() before we destroy it in ~Generator.
        std::suspend_always final_suspend() noexcept { return {}; }
        // This is exactly what `co_yield v` calls. We stash v, then suspend.
        std::suspend_always yield_value(T value) {
            current_value_ = std::move(value);
            return {};
        }
        void return_void() noexcept {}   // reaching the end of the body
        void unhandled_exception() { exception_ = std::current_exception(); }
    };

    using handle_t = std::coroutine_handle<promise_type>;

    explicit Generator(handle_t h) : handle_(h) {}
    Generator(const Generator&) = delete;             // frames are not copyable
    Generator& operator=(const Generator&) = delete;
    Generator(Generator&& o) noexcept : handle_(std::exchange(o.handle_, {})) {}
    Generator& operator=(Generator&& o) noexcept {
        if (this != &o) {
            if (handle_) handle_.destroy();
            handle_ = std::exchange(o.handle_, {});
        }
        return *this;
    }
    // We own the frame: destroy it here or leak heap memory.
    ~Generator() { if (handle_) handle_.destroy(); }

    // Manual drive: resume once, return true if a new value is ready. This is
    // the primitive a scheduler uses. Returns false when the coroutine finishes.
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
    const T& value() const { return handle_.promise().current_value_; }

    // Iterator + sentinel so a range-for loop works: `for (auto x : gen)`.
    class iterator {
    public:
        iterator() = default;
        explicit iterator(handle_t h) : handle_(h) {}
        iterator& operator++() {                 // advance to the next co_yield
            handle_.resume();
            if (handle_.done()) {
                auto e = handle_.promise().exception_;
                handle_ = {};                    // become the end iterator
                if (e) std::rethrow_exception(e);
            }
            return *this;
        }
        const T& operator*() const { return handle_.promise().current_value_; }
        // Comparing against std::default_sentinel_t: we are "at end" when the
        // coroutine has finished (or we never had a frame).
        bool operator==(std::default_sentinel_t) const {
            return !handle_ || handle_.done();
        }
    private:
        handle_t handle_{};
    };

    iterator begin() {
        if (handle_) {                           // prime the first value
            handle_.resume();
            if (handle_.done() && handle_.promise().exception_)
                std::rethrow_exception(handle_.promise().exception_);
        }
        return iterator{handle_};
    }
    std::default_sentinel_t end() { return {}; }

private:
    handle_t handle_;
};

// A finite lazy range, like Python's range(). The `co_yield` keyword is what
// makes this a coroutine returning a Generator<int>.
Generator<int> range(int start, int stop) {
    for (int i = start; i < stop; ++i) co_yield i;
}

// An INFINITE sequence -- legal because the consumer decides when to stop
// pulling. An eager function could never return this.
Generator<long long> fibonacci() {
    long long a = 0, b = 1;
    while (true) {
        co_yield a;
        long long next = a + b;
        a = b;
        b = next;
    }
}

// A generator that prints as it produces, so we can SEE laziness: values are
// computed only at the moment the consumer asks for them.
Generator<int> noisy_squares(int n) {
    for (int i = 1; i <= n; ++i) {
        std::cout << "    [producing " << i * i << "] ";
        co_yield i * i;
    }
}

// ============================================================================
// A lazy Task<T>: the async building block. Unlike a generator (many values via
// co_yield) a Task produces ONE result via co_return, and it composes: a Task
// can `co_await` another Task. We use "symmetric transfer" so that when a child
// finishes it jumps straight back to its awaiting parent with no extra stack
// frame -- the pattern real coroutine runtimes use to avoid stack overflow.
// ============================================================================
template <class T>
class Task {
public:
    struct promise_type {
        T value_{};
        std::exception_ptr exception_{};
        std::coroutine_handle<> continuation_{}; // who to resume when we finish

        Task get_return_object() {
            return Task{std::coroutine_handle<promise_type>::from_promise(*this)};
        }
        // Lazy: nothing runs until someone awaits or resumes us.
        std::suspend_always initial_suspend() noexcept { return {}; }

        // final_suspend hands control back to our awaiting parent (if any) via
        // symmetric transfer: returning a handle from await_suspend resumes it
        // directly instead of returning up the call stack.
        struct final_awaiter {
            bool await_ready() noexcept { return false; }
            std::coroutine_handle<> await_suspend(
                std::coroutine_handle<promise_type> h) noexcept {
                auto cont = h.promise().continuation_;
                return cont ? cont : std::noop_coroutine();
            }
            void await_resume() noexcept {}
        };
        final_awaiter final_suspend() noexcept { return {}; }
        void return_value(T v) { value_ = std::move(v); } // this is `co_return v`
        void unhandled_exception() { exception_ = std::current_exception(); }
    };

    using handle_t = std::coroutine_handle<promise_type>;

    explicit Task(handle_t h) : handle_(h) {}
    Task(const Task&) = delete;
    Task& operator=(const Task&) = delete;
    Task(Task&& o) noexcept : handle_(std::exchange(o.handle_, {})) {}
    Task& operator=(Task&& o) noexcept {
        if (this != &o) {
            if (handle_) handle_.destroy();
            handle_ = std::exchange(o.handle_, {});
        }
        return *this;
    }
    ~Task() { if (handle_) handle_.destroy(); }

    // This is what `co_await someTask` uses. The three awaiter methods:
    //   await_ready   -> false: we always suspend the parent and start the child
    //   await_suspend -> record the parent, then RETURN the child handle so the
    //                    child begins running immediately (symmetric transfer)
    //   await_resume  -> runs when the child is done; yields the child's result
    struct awaiter {
        handle_t child_;
        bool await_ready() noexcept { return false; }
        std::coroutine_handle<> await_suspend(
            std::coroutine_handle<> parent) noexcept {
            child_.promise().continuation_ = parent;
            return child_;
        }
        T await_resume() {
            if (child_.promise().exception_)
                std::rethrow_exception(child_.promise().exception_);
            return std::move(child_.promise().value_);
        }
    };
    awaiter operator co_await() { return awaiter{handle_}; }

    // Synchronously drive a top-level Task to completion and fetch its result.
    // A real runtime would pump an event loop here instead of a single resume.
    T get() {
        if (handle_ && !handle_.done()) handle_.resume();
        if (handle_.promise().exception_)
            std::rethrow_exception(handle_.promise().exception_);
        return std::move(handle_.promise().value_);
    }

private:
    handle_t handle_;
};

Task<int> square_task(int x) { co_return x * x; }

// Composes two child Tasks with co_await. Because the tasks are lazy, neither
// child runs until this coroutine awaits it.
Task<int> sum_of_squares(int a, int b) {
    int sa = co_await square_task(a);
    int sb = co_await square_task(b);
    co_return sa + sb;
}

// ============================================================================
// A trivial custom awaiter, to demystify co_await. This one never really
// suspends (await_ready returns true), so `co_await Logged{...}` just runs
// await_resume() inline -- but it shows the exact three-method shape the
// compiler expects from anything you co_await.
// ============================================================================
struct Logged {
    int payload;
    bool await_ready() const noexcept {
        std::cout << "    await_ready -> true (no real suspension needed)\n";
        return true;
    }
    void await_suspend(std::coroutine_handle<>) const noexcept {
        std::cout << "    await_suspend (skipped because await_ready was true)\n";
    }
    int await_resume() const noexcept {
        std::cout << "    await_resume -> delivering " << payload << "\n";
        return payload;
    }
};

Task<int> uses_trivial_awaiter() {
    int v = co_await Logged{99};   // expands into calls on Logged's three methods
    co_return v + 1;
}

// ------------------------------- demos --------------------------------------

void demo_generator_basics() {
    std::cout << "Demo 1: a lazy generator<int> driven by a range-for loop\n";
    std::cout << "  range(1, 6): ";
    for (int x : range(1, 6)) std::cout << x << ' ';
    std::cout << "\n";
    std::cout << "  A range-for calls begin()/end(); each ++ resumes the\n"
                 "  coroutine to its next co_yield. Nothing is precomputed.\n";
}

void demo_laziness() {
    std::cout << "Demo 2: laziness -- values appear only when pulled\n";
    auto g = noisy_squares(4);
    std::cout << "  generator created (body has NOT run yet)\n";
    std::cout << "  pulling two values:\n  ";
    g.move_next(); std::cout << "-> got " << g.value() << "\n  ";
    g.move_next(); std::cout << "-> got " << g.value() << "\n";
    std::cout << "  ...and we simply stop. The other two squares are never\n"
                 "  produced, and ~Generator destroys the frame cleanly.\n";
}

void demo_infinite_sequence() {
    std::cout << "Demo 3: an INFINITE fibonacci() generator, taking the first 10\n";
    std::cout << "  ";
    auto f = fibonacci();
    for (int i = 0; i < 10 && f.move_next(); ++i) std::cout << f.value() << ' ';
    std::cout << "\n  An eager function could never return an endless list; a\n"
                 "  coroutine can, because the consumer controls how far it runs.\n";
}

void demo_cooperative_scheduler() {
    std::cout << "Demo 4: cooperative scheduling -- one thread, round-robin\n";
    // Each "task" is a coroutine that yields a log line at each step. The
    // scheduler resumes them one step at a time, in turn. There is NO preemption
    // and NO thread: control moves only at co_yield. This is the essence of an
    // async event loop.
    auto worker = [](std::string name, int steps) -> Generator<std::string> {
        for (int i = 1; i <= steps; ++i)
            co_yield name + " step " + std::to_string(i);
    };

    std::vector<Generator<std::string>> tasks;
    tasks.push_back(worker("A", 3));
    tasks.push_back(worker("B", 2));
    tasks.push_back(worker("C", 4));

    std::cout << "  interleaving: ";
    bool progressed = true;
    while (progressed) {
        progressed = false;
        for (auto& t : tasks) {
            if (t.move_next()) {           // give this task one time-slice
                std::cout << "[" << t.value() << "] ";
                progressed = true;
            }
        }
    }
    std::cout << "\n  Notice A/B/C advance in lockstep and finish at different\n"
                 "  times -- the scheduler, not the kernel, decides who runs next.\n";
}

void demo_task_await() {
    std::cout << "Demo 5: a lazy Task<int> composed with co_await\n";
    auto t = sum_of_squares(3, 4);   // lazy: nothing has run yet
    std::cout << "  sum_of_squares(3,4) created but not started.\n";
    int result = t.get();            // now drive it: 3*3 + 4*4 = 25
    std::cout << "  result after co_await of two child tasks = " << result << "\n";
}

void demo_trivial_awaiter() {
    std::cout << "Demo 6: what co_await actually calls (a hand-written awaiter)\n";
    auto t = uses_trivial_awaiter();
    int r = t.get();
    std::cout << "  co_await Logged{99} then +1 = " << r << "\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 24: Cooperative Concurrency with C++20 Coroutines\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_generator_basics();
    std::cout << '\n';
    curriculum::demo_laziness();
    std::cout << '\n';
    curriculum::demo_infinite_sequence();
    std::cout << '\n';
    curriculum::demo_cooperative_scheduler();
    std::cout << '\n';
    curriculum::demo_task_await();
    std::cout << '\n';
    curriculum::demo_trivial_awaiter();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A function is a coroutine iff its body uses co_await, co_yield, or\n"
        "     co_return. Its state lives in a heap-allocated coroutine frame that\n"
        "     you own via a coroutine_handle and must destroy().\n"
        "  2. You define the semantics with a promise_type: get_return_object,\n"
        "     initial/final_suspend, yield_value (co_yield), return_value\n"
        "     (co_return), unhandled_exception.\n"
        "  3. A generator<T> is lazy: each co_yield produces one value and\n"
        "     suspends, so infinite sequences and pull-based iteration just work.\n"
        "  4. Cooperative scheduling means control changes ONLY at suspension\n"
        "     points. Between them a coroutine runs uninterrupted -- no preemption,\n"
        "     so its own locals need no mutex. A tiny scheduler can round-robin\n"
        "     many coroutines on a single thread (the async event-loop model).\n"
        "  5. co_await X calls X's awaiter: await_ready (skip suspension?),\n"
        "     await_suspend (park, optionally transfer to another coroutine),\n"
        "     await_resume (produce the awaited value). A Task<T> uses this to\n"
        "     compose asynchronous work with symmetric transfer.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Coroutines (C++20) -- the language rules: co_await/co_yield/
//   co_return, the promise type, and how the compiler builds the state machine
//   https://en.cppreference.com/w/cpp/language/coroutines
// - cppreference: std::coroutine_handle -- the non-owning handle you resume(),
//   destroy(), and query done() on to drive a suspended coroutine
//   https://en.cppreference.com/w/cpp/coroutine/coroutine_handle
// - Lewis Baker, "Coroutine Theory" -- the mental model behind suspend/resume
//   and symmetric transfer, from the author of cppcoro
//   https://lewissbaker.github.io/2017/09/25/coroutine-theory
// =============================================================================
