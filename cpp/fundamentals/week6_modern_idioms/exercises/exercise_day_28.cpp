#include <algorithm>
#include <cassert>
#include <cstdio>
#include <functional>
#include <memory>
#include <string>
#include <vector>

/*
Exercise - Day 28: Lambdas and Closures
=======================================

Problem:
    Implement four closure-returning / closure-using helpers in `curriculum`.

    1. make_sequence(start): return a callable that yields start, start+1, ...
       Use an init-capture `[n = start]` plus `mutable` so each closure owns and
       advances its OWN counter.
    2. make_accumulator(): return a callable int(int) that keeps a running total
       captured by value and returns the total so far after adding its argument.
    3. read_via_moved_ptr(payload): build a unique_ptr<string>, MOVE it into a
       closure with an init-capture, then invoke the closure and return the
       string it reads through the owned pointer.
    4. count_above(data, threshold): use std::count_if with a lambda that
       captures `threshold` to count values strictly greater than it.

Quiz:
Q1: What is a closure, concretely?
A1: an instance of the compiler-generated class for a lambda, whose data members
    are the captured variables. The lambda expression is the "type"; the closure
    is the object.

Q2: When does a lambda need `mutable`?
A2: when it must modify a by-value capture; the generated operator() is const by
    default, so writing to a captured-by-value member is otherwise ill-formed.

Q3: Why is capturing by reference and returning the lambda dangerous?
A3: the closure can outlive the referent, so the captured reference dangles and
    calling it is undefined behavior. Capture by value (or move) to make it own
    its state.
*/


namespace curriculum {

// A stateful generator: yields start, start+1, start+2, ...
std::function<int()> make_sequence(int start) {
    // TODO(you): [n = start]() mutable { return n++; }
    (void)start;
    return [] { return 0; };
}

// A running total: each call adds its argument to a by-value sum and returns it.
std::function<int(int)> make_accumulator() {
    // TODO(you): [sum = 0](int x) mutable { sum += x; return sum; }
    return [](int) { return 0; };
}

// Move a unique_ptr into a closure, then read the payload through it.
std::string read_via_moved_ptr(std::string payload) {
    // TODO(you): auto p = make_unique<string>(payload);
    //            auto reader = [q = std::move(p)] { return *q; };
    //            return reader();
    (void)payload;
    return {};
}

// Count values strictly greater than threshold using count_if + a capturing lambda.
int count_above(const std::vector<int>& data, int threshold) {
    // TODO(you): return count_if(..., [threshold](int x){ return x > threshold; });
    (void)data;
    (void)threshold;
    return 0;
}

}  // namespace curriculum


static void tests() {
    auto seq = curriculum::make_sequence(10);
    assert(seq() == 10);
    assert(seq() == 11);
    assert(seq() == 12);
    // A second sequence has independent state.
    auto seq2 = curriculum::make_sequence(0);
    assert(seq2() == 0);
    assert(seq() == 13);  // first sequence unaffected

    auto acc = curriculum::make_accumulator();
    assert(acc(3) == 3);
    assert(acc(4) == 7);
    assert(acc(5) == 12);

    assert(curriculum::read_via_moved_ptr("payload") == "payload");

    assert(curriculum::count_above({1, 6, 3, 8, 2, 9}, 5) == 3);  // 6, 8, 9
    assert(curriculum::count_above({1, 2, 3}, 5) == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
