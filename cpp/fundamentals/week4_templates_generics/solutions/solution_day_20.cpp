#include <cassert>
#include <cstdint>
#include <cstdio>
#include <vector>

/*
Solution - Day 20: Variadic Templates, Folds, CRTP
==================================================

Reference implementation. Compile & run:
    clang++ -std=c++20 -Wall -Wextra solution_day_20.cpp -o sol && ./sol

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
