#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>

/*
Exercise - Day 20: Variadic Templates, Folds, CRTP
==================================================

Instructions:
    1. Answer the quiz, then implement every TODO(you). The file compiles as
       given but ABORTS on an assertion until the stubs are filled in.
    2. Compile & run:  clang++ -std=c++20 -Wall -Wextra exercise_day_20.cpp -o ex && ./ex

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

// (a) Product via a fold expression with identity 1.
template <typename... Ts>
auto product(Ts... args) {
    // TODO(you): return the product of all args using a fold, e.g. (1 * ... * args).
    return (args + ... + 0);  // wrong: sums instead of multiplying
}

// (b) Append every argument with a comma fold.
template <typename T, typename... Args>
void push_all(std::vector<T>& v, const Args&... args) {
    // TODO(you): push_back each arg using a comma fold, e.g.
    //            (v.push_back(static_cast<T>(args)), ...);
    (void)v;
    ((void)args, ...);  // wrong: pushes nothing
}

// (c) CRTP counter base: static dispatch into Derived::on_tick, no vtable.
template <typename Derived>
class Counter {
public:
    void tick() {
        // TODO(you): increment count_ and call the derived on_tick(count_) via
        //            static_cast<Derived*>(this)->on_tick(count_).
    }
    std::int64_t count() const { return count_; }

private:
    std::int64_t count_ = 0;
};

class LoudCounter : public Counter<LoudCounter> {
public:
    void on_tick(std::int64_t n) { last_ = n; }
    std::int64_t last() const { return last_; }

private:
    std::int64_t last_ = -1;
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) product.
    assert(product(1, 2, 3, 4) == 24);

    // (b) push_all.
    std::vector<int> v;
    push_all(v, 10, 20, 30);
    assert(v.size() == 3);
    assert(v.back() == 30);

    // (c) CRTP counter.
    LoudCounter c;
    c.tick();
    c.tick();
    assert(c.count() == 2);
    assert(c.last() == 2);  // on_tick received the latest count
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
