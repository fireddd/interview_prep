#include <cassert>
#include <cstdio>
#include <utility>
#include <vector>

/*
Exercise - Day 1: Value and Reference Semantics
===============================================

Problem:
    Implement a small "column" abstraction the way a trading system would want
    it: a value type that OWNS its data so copies are independent, but that also
    supports cheap MOVE so passing it around does not re-allocate.

    1. Implement Column with:
         - value semantics (deep copy: copies are independent)
         - a noexcept move constructor and move assignment that leave the source
           empty-but-valid (Rule of 5, correctly)
         - a sum() read-only accessor taken by const&
         - a scale(k) mutator that multiplies every element in place
    2. scale_in_place(Column&) mutates through a reference and
       scale_copy(Column) mutates a by-value copy; only the first changes the
       caller's object.
    3. std::move on an lvalue selects the move constructor.

    Fill in every TODO(you) below until tests() passes.

Quiz:
Q1: What state must a moved-from object be left in?
A1: valid but unspecified -- destructible and assignable, contents undefined

Q2: Why should move operations be marked noexcept?
A2: so containers like std::vector can move (not copy) elements on reallocation

Q3: When you take a sink parameter by value and std::move it into a member,
    how many copies happen for an lvalue argument vs an rvalue argument?
A3: one copy for an lvalue (into the parameter), zero copies for an rvalue
    (it is moved into the parameter, then moved into the member)
*/


namespace curriculum {

class Column {
public:
    Column() = default;
    explicit Column(std::vector<double> vals) : data_(std::move(vals)) {}

    // Copy: independent deep copy (copies must NOT alias each other's data).
    Column(const Column& other) {
        (void)other;
        // TODO(you): deep-copy other.data_ into data_.
    }
    Column& operator=(const Column& other) {
        (void)other;
        // TODO(you): deep-copy assign (guard against self-assignment).
        return *this;
    }

    // Move: steal the buffer, leave source empty-but-valid.
    Column(Column&& other) noexcept {
        (void)other;
        // TODO(you): steal other.data_ so this owns it and other is emptied.
    }
    Column& operator=(Column&& other) noexcept {
        (void)other;
        // TODO(you): move-assign other.data_ into data_.
        return *this;
    }

    ~Column() = default;

    void scale(double k) {
        (void)k;
        // TODO(you): multiply every element by k in place.
    }
    double sum() const {  // read-only accessor
        // TODO(you): return the sum of all elements.
        return 0.0;
    }
    std::size_t size() const { return data_.size(); }

private:
    std::vector<double> data_;
};

void scale_in_place(Column& c) { c.scale(2.0); }   // mutate through reference
void scale_copy(Column c) { c.scale(2.0); }        // mutate a by-value copy

}  // namespace curriculum


static void tests() {
    using curriculum::Column;

    // sum() read-only accessor
    Column base(std::vector<double>{1.0, 2.0, 3.0});
    assert(base.size() == 3);
    assert(base.sum() == 6.0);

    // deep-copy independence (copy constructor)
    Column copy = base;
    assert(copy.sum() == 6.0);
    copy.scale(2.0);
    assert(copy.sum() == 12.0);
    assert(base.sum() == 6.0);  // original must be unchanged

    // deep-copy independence (copy assignment)
    Column assigned;
    assigned = base;
    assigned.scale(10.0);
    assert(assigned.sum() == 60.0);
    assert(base.sum() == 6.0);

    // scale_copy mutates a copy only; scale_in_place mutates the caller
    curriculum::scale_copy(base);
    assert(base.sum() == 6.0);
    curriculum::scale_in_place(base);
    assert(base.sum() == 12.0);

    // move leaves the source empty-but-valid
    Column moved = std::move(base);
    assert(moved.sum() == 12.0);
    assert(base.size() == 0);

    // move assignment
    Column target(std::vector<double>{99.0});
    target = std::move(moved);
    assert(target.sum() == 12.0);
    assert(moved.size() == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
