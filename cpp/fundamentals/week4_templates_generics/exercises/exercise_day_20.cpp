#include <cstdint>
#include <iostream>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 20: Variadic Templates, Folds, CRTP
==================================================

Instructions:
    1. Answer the quiz, then read solution_demo().
    2. Compile directly:  g++ -std=c++20 -pthread exercise_day_20.cpp

Problem:
    (a) Write `product(args...)` using a fold expression.
    (b) Write `push_all(vec, args...)` that appends every argument to a vector
        using a comma fold.
    (c) Implement a CRTP base `Counter<Derived>` that provides a `tick()` that
        forwards to the derived `on_tick()` and keeps a running count with no
        virtual functions.

Quiz:
Q1: What does `(args + ...)` expand to for args = a,b,c?
A1: (a + (b + c)) -- a unary right fold.

Q2: Why is CRTP dispatch resolvable at compile time?
A2: The base stores the concrete Derived type as a template parameter, so
    static_cast<Derived*>(this)->f() names an exact function -- no vtable.

Q3: What is the classic CRTP hazard?
A3: Calling a Derived method from the base constructor: Derived is not yet
    constructed, so the static_cast'd call is undefined behavior.

*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// (a) Product via a binary left fold with identity 1.
template <typename... Ts>
auto product(Ts... args) {
    return (1 * ... * args);
}

// (b) Append every argument with a comma fold.
template <typename T, typename... Args>
void push_all(std::vector<T>& v, const Args&... args) {
    (v.push_back(static_cast<T>(args)), ...);
}

// (c) CRTP counter base: static dispatch into Derived::on_tick, no vtable.
template <typename Derived>
class Counter {
public:
    void tick() {
        ++count_;
        static_cast<Derived*>(this)->on_tick(count_);
    }
    std::int64_t count() const { return count_; }

private:
    std::int64_t count_ = 0;
};

class LoudCounter : public Counter<LoudCounter> {
public:
    void on_tick(std::int64_t n) {
        std::cout << "    tick #" << n << '\n';
    }
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 20:\n";
    std::cout << "  - Add an all_of(pred, args...) using a logical fold.\n";
    std::cout << "  - Add a CRTP mixin that synthesizes operator!= from operator==.\n";
    std::cout << "  - Implement my_apply(f, tuple) with std::index_sequence + a comma fold.\n";
}

void solution_demo() {
    using namespace curriculum;
    std::cout << "\nReference solution demo:\n";
    print_topics({
        "product via a fold expression",
        "push_all via a comma fold over a pack",
        "CRTP static dispatch (no vtable)",
        "running count kept in the CRTP base"
    });

    std::cout << "  product(1,2,3,4) = " << product(1, 2, 3, 4) << '\n';

    std::vector<int> v;
    push_all(v, 10, 20, 30);
    std::cout << "  push_all -> size=" << v.size() << " back=" << v.back() << '\n';

    LoudCounter c;
    c.tick();
    c.tick();
    std::cout << "  LoudCounter count=" << c.count() << '\n';
}

int main() {
    todo_practice();
    solution_demo();
    return 0;
}
