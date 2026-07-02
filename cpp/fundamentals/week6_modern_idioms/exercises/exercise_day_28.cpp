#include <algorithm>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <vector>

/*
Exercise - Day 28: Lambdas and Closures
=======================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: What is a closure, concretely?
A1: an instance of the compiler-generated class for a lambda, whose data members
    are the captured variables.

Q2: When does a lambda need `mutable`?
A2: when it must modify a by-value capture; operator() is const by default.

Q3: Why is capturing by reference and returning the lambda dangerous?
A3: the closure outlives the referent, so the captured reference dangles -> UB.

*/


namespace curriculum {

// Reference solution helpers -------------------------------------------------

// A stateful generator built with init-capture + mutable.
std::function<int()> make_sequence(int start) {
    return [n = start]() mutable { return n++; };  // owns its counter (by value)
}

void solution_lambdas() {
    std::cout << "Solution: captures, mutable, init-capture, generic lambda\n";

    // mutable per-closure state:
    auto seq = make_sequence(10);
    std::cout << "  seq: " << seq() << ' ' << seq() << ' ' << seq() << '\n';

    // init-capture moves a unique_ptr into the closure:
    auto owner = std::make_unique<std::string>("payload");
    auto reader = [p = std::move(owner)] { return *p; };
    std::cout << "  moved-in closure: " << reader() << '\n';

    // generic lambda as an inlined comparator:
    std::vector<int> v{5, 1, 4, 2, 3};
    std::sort(v.begin(), v.end(), [](auto a, auto b) { return a < b; });
    std::cout << "  sorted front=" << v.front() << " back=" << v.back() << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 28: lambdas & closures\n";
    std::cout << "  - Write a mutable counter lambda with an init-capture.\n";
    std::cout << "  - Move a unique_ptr into a closure and read through it.\n";
    std::cout << "  - Use count_if with a lambda predicate.\n";

    // TODO: implement a running total as a mutable closure that adds each call's
    // argument to an accumulated sum captured by value.
    auto accumulate = [sum = 0](int x) mutable { sum += x; return sum; };
    std::cout << "    running total: " << accumulate(3) << ' '
              << accumulate(4) << ' ' << accumulate(5) << '\n';

    // TODO: count how many values are strictly greater than a captured threshold.
    std::vector<int> data{1, 6, 3, 8, 2, 9};
    int threshold = 5;
    auto above = std::count_if(data.begin(), data.end(),
                               [threshold](int x) { return x > threshold; });
    std::cout << "    values > " << threshold << ": " << above << '\n';

    // Demonstrate the SAFE (owning) escaping closure.
    std::function<std::string()> greeter = [name = std::string("world")] {
        return "hello, " + name;
    };
    std::cout << "    " << greeter() << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_lambdas();
    return 0;
}
