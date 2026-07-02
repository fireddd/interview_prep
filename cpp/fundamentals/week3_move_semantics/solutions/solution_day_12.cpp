#include <cassert>
#include <cstddef>
#include <cstdio>
#include <type_traits>
#include <utility>

/*
Solution - Day 12: Move Constructor and Move Assignment
=======================================================

Quiz:
Q1: After you move from an object, what is guaranteed about its state?
A1: it is valid but unspecified -- you may destroy it or assign to it, but must
    not assume its value; here we leave it explicitly empty (size 0, null ptr).

Q2: What must a move constructor do to the source object's pointer?
A2: null it out after stealing, so the source destructor does not free the buffer
    the moved-to object now owns (otherwise: double free).

Q3: Why declare move members noexcept?
A3: so std::vector and other containers move (not copy) elements during growth,
    preserving the strong exception guarantee only when moves cannot throw.
*/


namespace practice {

class Vec2 {
public:
    static long allocations;

    Vec2() = default;
    explicit Vec2(std::size_t n) : n_(n), p_(n ? (++allocations, new double[n]{}) : nullptr) {}

    Vec2(const Vec2& o) : n_(o.n_), p_(o.n_ ? (++allocations, new double[o.n_]) : nullptr) {
        for (std::size_t i = 0; i < n_; ++i) p_[i] = o.p_[i];
    }
    Vec2& operator=(const Vec2& o) {
        if (this != &o) { Vec2 tmp(o); swap(tmp); }
        return *this;
    }

    Vec2(Vec2&& o) noexcept : n_(o.n_), p_(o.p_) {
        o.n_ = 0;
        o.p_ = nullptr;
    }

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

    void swap(Vec2& o) noexcept {
        std::swap(n_, o.n_);
        std::swap(p_, o.p_);
    }

private:
    std::size_t n_ = 0;
    double* p_ = nullptr;
};

long Vec2::allocations = 0;

}  // namespace practice


static void tests() {
    using practice::Vec2;

    static_assert(std::is_nothrow_move_constructible_v<Vec2>);
    static_assert(std::is_nothrow_move_assignable_v<Vec2>);

    {
        Vec2 a(5);
        long before = Vec2::allocations;
        Vec2 b(std::move(a));
        assert(b.size() == 5);
        assert(a.size() == 0);
        assert(Vec2::allocations == before);
    }

    {
        Vec2 a(7);
        Vec2 b(3);
        long before = Vec2::allocations;
        b = std::move(a);
        assert(b.size() == 7);
        assert(a.size() == 0);
        assert(Vec2::allocations == before);
    }

    {
        Vec2 a(4);
        Vec2* alias = &a;              // alias hides the self-move from -Wself-move
        a = std::move(*alias);
        assert(a.size() == 4 || a.size() == 0);
    }
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
