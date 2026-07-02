#include <cassert>
#include <cstddef>
#include <cstdio>
#include <utility>
#include <vector>

/*
Exercise - Day 7: Rule of Zero / Three / Five
=============================================

Instructions:
    1. Read the quiz answers.
    2. Complete the DynArray copy constructor (deep copy) and move constructor
       (steal the pointer and empty the source).
    3. Do NOT peek at solutions/solution_day_07.cpp until tests() passes.
    4. Compile: clang++ -std=c++20 -Wall -Wextra exercise_day_07.cpp && ./a.out

Problem:
    Implement DynArray, a minimal owning dynamic array, following the Rule of
    Five: destructor, copy ctor (deep copy), move ctor (steal), and a single
    copy-and-swap assignment operator. Then contrast it with a Rule-of-Zero
    version that holds a std::vector and writes NONE of them. Prove: copies are
    independent (no double free) and moves leave the source empty.

Quiz:
Q1: If you write a destructor, which other special members should you consider?
A1: The copy ctor, copy assignment, and (for performance) the move ctor and move
    assignment -- the Rule of Three/Five. Or eliminate all of them via Rule of Zero.

Q2: Why take the parameter BY VALUE in copy-and-swap assignment?
A2: The parameter is built by the caller using copy or move as appropriate; then
    swapping gives self-assignment safety and the strong exception guarantee.

Q3: What happens to implicit move members when you declare a destructor?
A3: They are not generated; operations that look like moves silently become copies.
*/


namespace curriculum {

// Rule of Five: a hand-managed owning array (to practice the mechanics).
class DynArray {
public:
    DynArray() = default;
    explicit DynArray(std::size_t n) : size_(n), data_(new int[n]{}) {}

    // Destructor
    ~DynArray() { delete[] data_; }

    // Copy ctor: deep copy so each instance owns its own storage.
    DynArray(const DynArray& other)
        : size_(other.size_), data_(other.size_ ? new int[other.size_]{} : nullptr) {
        // TODO(you): copy every element from other.data_ into data_ so the two
        // arrays are fully independent. (Right now data_ is only zero-filled.)
    }

    // Move ctor: steal the pointer; leave source empty and destructible.
    DynArray(DynArray&& other) noexcept
        : size_(other.size_), data_(other.data_) {
        // TODO(you): null out the source (size_ = 0, data_ = nullptr) so that
        // its destructor is a no-op and no storage is double-freed.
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
    int operator[](std::size_t i) const { return data_[i]; }

private:
    std::vector<int> data_;  // manages copy/move/destroy for us
};

}  // namespace curriculum


static void tests() {
    using curriculum::DynArray;
    using curriculum::VecArray;

    DynArray a(3);
    a[0] = 10;
    a[1] = 20;
    a[2] = 30;

    // Copy ctor must deep-copy every element.
    DynArray b = a;
    assert(b.size() == 3);
    assert(b[0] == 10 && b[1] == 20 && b[2] == 30);

    // Mutating the copy must not touch the original (independent storage).
    b[0] = 99;
    assert(a[0] == 10);
    assert(b[0] == 99);

    // Move ctor must steal storage AND empty the source.
    DynArray c = std::move(a);
    assert(c.size() == 3);
    assert(c[0] == 10 && c[2] == 30);
    assert(a.size() == 0);  // source emptied so its dtor is a no-op

    // Copy-and-swap assignment gives an independent deep copy.
    DynArray d(1);
    d = c;
    assert(d.size() == 3);
    assert(d[2] == 30);
    d[2] = -1;
    assert(c[2] == 30);

    // Rule of Zero: the compiler-generated members already do the right thing.
    VecArray v(4);
    v[3] = 7;
    VecArray vcopy = v;
    vcopy[3] = 8;
    assert(v[3] == 7 && vcopy[3] == 8);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
