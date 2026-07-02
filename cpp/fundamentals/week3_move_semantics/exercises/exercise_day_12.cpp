#include <iostream>
#include <string>
#include <utility>
#include <vector>

/*
Exercise - Day 12: Move Constructor and Move Assignment
=======================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: After you move from an object, what is guaranteed about its state?
A1: it is valid but unspecified -- you may destroy it or assign to it, but must
    not assume its value; here we leave it explicitly empty (size 0, null ptr)

Q2: What must a move constructor do to the source object's pointer?
A2: null it out after stealing, so the source destructor does not free the buffer
    the moved-to object now owns (otherwise: double free)

Q3: Why declare move members noexcept?
A3: so std::vector and other containers move (not copy) elements during growth,
    preserving the strong exception guarantee only when moves cannot throw
*/


namespace curriculum {

// A resource-owning string-ish type with instrumented special members.
class Owner {
public:
    Owner() = default;
    explicit Owner(const char* s) : data_(new std::string(s)) {}

    Owner(const Owner& o)
        : data_(o.data_ ? new std::string(*o.data_) : nullptr) {
        std::cout << "    [copy ctor]\n";
    }
    Owner(Owner&& o) noexcept : data_(o.data_) {
        o.data_ = nullptr;                  // steal + null-out
        std::cout << "    [move ctor]\n";
    }
    Owner& operator=(const Owner& o) {
        std::cout << "    [copy assign]\n";
        Owner tmp(o);
        swap(*this, tmp);
        return *this;
    }
    Owner& operator=(Owner&& o) noexcept {
        std::cout << "    [move assign]\n";
        if (this != &o) { delete data_; data_ = o.data_; o.data_ = nullptr; }
        return *this;
    }
    ~Owner() { delete data_; }

    bool empty() const { return data_ == nullptr; }
    const std::string& value() const { return *data_; }

    friend void swap(Owner& a, Owner& b) noexcept { std::swap(a.data_, b.data_); }

private:
    std::string* data_ = nullptr;
};

void solution_demo() {
    std::cout << "Reference solution: move steals, copy duplicates\n";
    Owner a("hello");
    Owner b(std::move(a));               // move ctor
    std::cout << "  a.empty()=" << a.empty() << " b.value()=" << b.value() << '\n';
    Owner c("world");
    c = std::move(b);                    // move assign
    std::cout << "  b.empty()=" << b.empty() << " c.value()=" << c.value() << '\n';
}

}  // namespace curriculum


// TODO: complete Vec2's move members so a move leaves the source empty and the
// destination owns the buffer. The copy members are provided; do NOT let a move
// perform a deep copy.
namespace practice {

class Vec2 {
public:
    Vec2() = default;
    explicit Vec2(std::size_t n) : n_(n), p_(new double[n]{}) {}

    Vec2(const Vec2& o) : n_(o.n_), p_(o.n_ ? new double[o.n_] : nullptr) {
        for (std::size_t i = 0; i < n_; ++i) p_[i] = o.p_[i];
    }

    // TODO: implement a move constructor that steals o's buffer and nulls it.
    Vec2(Vec2&& o) noexcept {
        // TODO: transfer n_ and p_ from o, then reset o to empty.
        n_ = o.n_;
        p_ = o.p_;
        o.n_ = 0;
        o.p_ = nullptr;
    }

    // TODO: implement move assignment (release self, steal, empty source).
    Vec2& operator=(Vec2&& o) noexcept {
        if (this != &o) {
            delete[] p_;
            n_ = o.n_;
            p_ = o.p_;
            o.n_ = 0;
            o.p_ = nullptr;
        }
        return *this;
    }

    ~Vec2() { delete[] p_; }

    std::size_t size() const { return n_; }

private:
    std::size_t n_ = 0;
    double* p_ = nullptr;
};

}  // namespace practice


void todo_practice() {
    std::cout << "TODO practice for Day 12: Move Constructor and Move Assignment\n";
    practice::Vec2 a(5);
    practice::Vec2 b(std::move(a));
    if (a.size() != 0)
        std::cout << "  [ ] move ctor did not empty the source\n";
    if (b.size() != 5)
        std::cout << "  [ ] move ctor did not transfer the buffer\n";
    std::cout << "  - Add a self-move test: a = std::move(a); must not crash.\n";
    std::cout << "  - Confirm no double-free by running under a sanitizer.\n";
}


int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_demo();
    return 0;
}
