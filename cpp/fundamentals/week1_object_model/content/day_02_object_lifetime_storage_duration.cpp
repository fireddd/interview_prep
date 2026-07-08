#include <chrono>
#include <iostream>
#include <memory>
#include <mutex>
#include <new>
#include <string>
#include <thread>
#include <vector>

/*
Day 2: Object Lifetime and Storage Duration
===========================================

An object's *storage duration* answers "when are the bytes allocated and freed?"
and its *lifetime* answers "between which two points is it legal to use the
object?". These are related but distinct: raw storage can exist before an object
is constructed in it and after it is destroyed. Mastering the four storage
durations, the order of construction/destruction, and where the standard draws
the lifetime boundaries is what lets you reason about static-init-order fiascos,
RAII, and placement-new arenas (the capstone) without hand-waving.

Topics Covered:
    1. the four storage durations: automatic, static, dynamic, thread-local
    2. object lifetime begins after construction, ends at destruction
    3. RAII: tie a resource's lifetime to an automatic object's scope
    4. deterministic destruction order (reverse of construction, LIFO)
    5. static initialization order fiasco and the Meyers singleton fix
    6. thread_local storage: one instance per thread
    7. temporaries and lifetime extension by a const reference
    8. HFT angle: RAII + stack/arena lifetimes avoid GC pauses and leaks

Expert checkpoints:
    - Name the storage duration of any object and when its bytes are reclaimed.
    - Explain why members/bases destruct in reverse construction order.
    - Diagnose a static-init-order bug and fix it with a function-local static.
    - State the exact point at which a temporary is destroyed (end of full-expr).
    - Distinguish "storage freed" from "object's lifetime ended".
*/


namespace curriculum {

// --- RAII: lifetime of a scope guard prints on construction/destruction ----
class ScopedTimer {
public:
    explicit ScopedTimer(std::string name)
        : name_(std::move(name)),
          start_(std::chrono::steady_clock::now()) {
        std::cout << "    [ctor] enter scope '" << name_ << "'\n";
    }
    ~ScopedTimer() {
        auto us = std::chrono::duration_cast<std::chrono::microseconds>(
                      std::chrono::steady_clock::now() - start_).count();
        std::cout << "    [dtor] leave scope '" << name_ << "' after ~"
                  << (us >= 0 ? us : 0) << "us\n";
    }
private:
    std::string name_;
    std::chrono::steady_clock::time_point start_;
};

void demo_automatic_and_raii() {
    std::cout << "Demo: automatic storage + RAII (deterministic dtor)\n";
    ScopedTimer outer("outer");
    {
        ScopedTimer inner("inner");  // destroyed at end of this block
        std::this_thread::sleep_for(std::chrono::microseconds(50));
    }
    std::cout << "  back in outer scope (inner already destroyed)\n";
}

// --- Destruction order is LIFO / reverse of construction -------------------
struct Tracer {
    explicit Tracer(int id) : id_(id) { std::cout << "    construct #" << id_ << '\n'; }
    ~Tracer() { std::cout << "    destroy   #" << id_ << '\n'; }
    int id_;
};

void demo_destruction_order() {
    std::cout << "Demo: members/locals destruct in reverse construction order\n";
    Tracer a(1);
    Tracer b(2);
    Tracer c(3);
    std::cout << "  end of scope -> expect destroy 3, 2, 1\n";
}

// --- Static initialization order fiasco and its fix ------------------------
// A function-local static ("Meyers singleton") is initialized on first use,
// which sidesteps the undefined cross-translation-unit init order of namespace
// statics and is thread-safe since C++11.
class Config {
public:
    static Config& instance() {
        static Config cfg;   // constructed exactly once, on first call
        return cfg;
    }
    int tick_size() const { return tick_size_; }
private:
    Config() : tick_size_(1) { std::cout << "    [Config] initialized on first use\n"; }
    int tick_size_;
};

void demo_static_local() {
    std::cout << "Demo: function-local static avoids init-order fiasco\n";
    std::cout << "  first access:\n";
    std::cout << "  tick_size=" << Config::instance().tick_size() << '\n';
    std::cout << "  second access (no re-init):\n";
    std::cout << "  tick_size=" << Config::instance().tick_size() << '\n';
}

// --- thread_local: one object per thread -----------------------------------
thread_local int g_thread_ticket = 0;

void demo_thread_local() {
    std::cout << "Demo: thread_local storage -> per-thread instance\n";
    std::mutex out_mu;
    auto work = [&](int base) {
        g_thread_ticket = base;          // each thread has its own copy
        std::this_thread::sleep_for(std::chrono::microseconds(100));
        std::lock_guard<std::mutex> lk(out_mu);
        std::cout << "  thread base=" << base
                  << " sees g_thread_ticket=" << g_thread_ticket << '\n';
    };
    std::thread t1(work, 10);
    std::thread t2(work, 20);
    t1.join();
    t2.join();
    std::cout << "  main thread g_thread_ticket=" << g_thread_ticket
              << " (independent)\n";
}

// --- Dynamic storage: explicit new/delete vs RAII ownership ----------------
void demo_dynamic_storage() {
    std::cout << "Demo: dynamic storage duration owned via unique_ptr (RAII)\n";
    auto p = std::make_unique<Tracer>(42);  // heap object, freed at scope exit
    std::cout << "  heap object id=" << p->id_ << " will free at scope end\n";
}

// --- Temporary lifetime: destroyed at end of the full expression -----------
struct Loud {
    Loud() { std::cout << "    temp construct\n"; }
    ~Loud() { std::cout << "    temp destruct\n"; }
    int value() const { return 7; }
};

void demo_temporary_lifetime() {
    std::cout << "Demo: temporary destroyed at end of full-expression\n";
    int v = Loud().value();  // temp lives until the ';' completes
    std::cout << "  used temp, value=" << v << " (temp already gone)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 2: Object Lifetime and Storage Duration\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_automatic_and_raii();
    curriculum::demo_destruction_order();
    curriculum::demo_static_local();
    curriculum::demo_thread_local();
    curriculum::demo_dynamic_storage();
    curriculum::demo_temporary_lifetime();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Four storage durations: automatic, static, dynamic, thread_local.\n";
    std::cout << "  2. Lifetime = [after construction, at destruction]; storage can\n";
    std::cout << "     outlive/pre-date the object (basis for placement-new arenas).\n";
    std::cout << "  3. RAII binds resource lifetime to scope; dtors run in LIFO order.\n";
    std::cout << "  4. Function-local statics fix the static-init-order fiasco and are\n";
    std::cout << "     thread-safe to initialize since C++11.\n";
    std::cout << "  5. thread_local gives each thread its own instance.\n";
    std::cout << "  6. A temporary dies at the end of its full-expression unless a\n";
    std::cout << "     const&/rvalue-ref extends it. HFT favors stack/arena lifetimes.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Lifetime — when an object's lifetime begins and ends, and
//   what you may legally do to it at the edges
//   https://en.cppreference.com/w/cpp/language/lifetime
// - cppreference: Storage duration — automatic, dynamic, static, and thread
//   storage and their init/destruction order
//   https://en.cppreference.com/w/cpp/language/storage_duration
// =============================================================================
