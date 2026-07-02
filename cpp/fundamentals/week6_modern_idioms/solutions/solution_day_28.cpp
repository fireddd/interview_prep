#include <algorithm>
#include <cassert>
#include <cstdio>
#include <functional>
#include <memory>
#include <string>
#include <vector>

/*
Solution - Day 28: Lambdas and Closures
=======================================
Complete, self-checking implementation. See exercises/exercise_day_28.cpp for
the problem statement and quiz.
*/


namespace curriculum {

std::function<int()> make_sequence(int start) {
    return [n = start]() mutable { return n++; };
}

std::function<int(int)> make_accumulator() {
    return [sum = 0](int x) mutable { sum += x; return sum; };
}

std::string read_via_moved_ptr(std::string payload) {
    auto p = std::make_unique<std::string>(std::move(payload));
    auto reader = [q = std::move(p)] { return *q; };
    return reader();
}

int count_above(const std::vector<int>& data, int threshold) {
    return static_cast<int>(std::count_if(
        data.begin(), data.end(),
        [threshold](int x) { return x > threshold; }));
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
