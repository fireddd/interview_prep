#include <cstddef>
#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 7: Rule of Zero / Three / Five
=============================================

Instructions:
    1. Read the quiz answers, then complete the five special members.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile: g++ -std=c++20 -pthread exercise_day_07.cpp && ./a.out

Problem:
    Implement DynArray<int>, a minimal owning dynamic array, following the Rule
    of Five: destructor, copy ctor (deep copy), move ctor (steal), and a single
    copy-and-swap assignment operator. Then contrast it with a Rule-of-Zero
    version that holds a std::vector and writes NONE of them. Prove: copies are
    independent (no double free) and moves leave the source empty.

Quiz:
Q1: If you write a destructor, which other special members should you consider?
A1: the copy ctor, copy assignment, and (for performance) the move ctor and move
    assignment -- the Rule of Three/Five. Or eliminate all of them via Rule of Zero.

Q2: Why take the parameter BY VALUE in copy-and-swap assignment?
A2: the parameter is built by the caller using copy or move as appropriate; then
    swapping gives self-assignment safety and the strong exception guarantee.

Q3: What happens to implicit move members when you declare a destructor?
A3: they are not generated; operations that look like moves silently become copies.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// Rule of Five: a hand-managed owning array (to practice the mechanics).
class DynArray {
public:
    DynArray() = default;
    explicit DynArray(std::size_t n) : size_(n), data_(new int[n]{}) {}

    // Destructor
    ~DynArray() { delete[] data_; }

    // Copy ctor: deep copy so each instance owns its own storage.
    DynArray(const DynArray& other)
        : size_(other.size_), data_(other.size_ ? new int[other.size_] : nullptr) {
        // TODO: copy element-by-element from other.data_ into data_.
        for (std::size_t i = 0; i < size_; ++i) data_[i] = other.data_[i];
    }

    // Move ctor: steal the pointer; leave source empty and destructible.
    DynArray(DynArray&& other) noexcept
        : size_(other.size_), data_(other.data_) {
        // TODO: null out the source so its destructor is a no-op.
        other.size_ = 0;
        other.data_ = nullptr;
    }

    // Unified copy/move assignment via copy-and-swap.
    DynArray& operator=(DynArray other) noexcept {
        swap(*this, other);
        return *this;
    }

    friend void swap(DynArray& a, DynArray& b) noexcept {
        using std::swap;
        swap(a.size_, b.size_);
        swap(a.data_, b.data_);
    }

    std::size_t size() const noexcept { return size_; }
    int& operator[](std::size_t i) { return data_[i]; }
    int operator[](std::size_t i) const { return data_[i]; }

private:
    std::size_t size_ = 0;
    int* data_ = nullptr;
};

// Rule of Zero: identical ownership guarantees, zero special members written.
class VecArray {
public:
    explicit VecArray(std::size_t n) : data_(n, 0) {}
    std::size_t size() const noexcept { return data_.size(); }
    int& operator[](std::size_t i) { return data_[i]; }
private:
    std::vector<int> data_;  // manages copy/move/destroy for us
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 7: Rule of Zero/Three/Five\n";
    std::cout << "  - Complete DynArray's copy ctor (deep copy) and move ctor (steal).\n";
    std::cout << "  - Verify copies are independent and moves empty the source.\n";
    std::cout << "  - Note that VecArray needs none of it (Rule of Zero).\n";
}

void solution_demo() {
    using curriculum::DynArray;
    using curriculum::VecArray;

    DynArray a(3);
    a[0] = 10; a[1] = 20; a[2] = 30;

    DynArray b = a;             // copy ctor: deep copy
    b[0] = 99;                  // mutate the copy only
    std::cout << "  deep copy: a[0]=" << a[0] << " b[0]=" << b[0]
              << " (independent => no double free)\n";

    DynArray c = std::move(a);  // move ctor: steal
    std::cout << "  after move: c.size=" << c.size()
              << " a.size=" << a.size() << " (source emptied)\n";

    DynArray d(1);
    d = c;                      // copy assignment (copy-and-swap)
    std::cout << "  copy-assign: d[2]=" << d[2] << '\n';

    VecArray v(4);              // Rule of Zero
    v[3] = 7;
    VecArray vcopy = v;         // compiler-generated deep copy
    std::cout << "  Rule of Zero VecArray copy works with no special members: vcopy[3]="
              << vcopy[3] << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
