#include <algorithm>
#include <iostream>
#include <memory>
#include <string>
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
    2. Write scale_in_place(Column&) that mutates through a reference and
       scale_copy(Column) that mutates a by-value copy, and show the caller's
       object is only changed by the first.
    3. Show that std::move on an lvalue selects the move constructor.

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

    // Copy: independent deep copy (vector does the work -> Rule of 0 would also
    // suffice, but we spell it out to make the semantics explicit).
    Column(const Column& other) : data_(other.data_) {
        std::cout << "    [copy] duplicated " << data_.size() << " values\n";
    }
    Column& operator=(const Column& other) {
        if (this != &other) data_ = other.data_;
        return *this;
    }

    // Move: steal the buffer, leave source empty-but-valid.
    Column(Column&& other) noexcept : data_(std::move(other.data_)) {
        std::cout << "    [move] stole buffer (no allocation)\n";
    }
    Column& operator=(Column&& other) noexcept {
        data_ = std::move(other.data_);
        return *this;
    }

    ~Column() = default;

    void scale(double k) { for (double& d : data_) d *= k; }
    double sum() const {  // read-only accessor
        double s = 0.0;
        for (double d : data_) s += d;
        return s;
    }
    std::size_t size() const { return data_.size(); }

private:
    std::vector<double> data_;
};

void scale_in_place(Column& c) { c.scale(2.0); }   // mutate through reference
void scale_copy(Column c) { c.scale(2.0); }        // mutate a by-value copy

void solution() {
    std::cout << "Solution: value semantics + correct move\n";
    Column base(std::vector<double>{1.0, 2.0, 3.0});
    std::cout << "  base.sum()=" << base.sum() << '\n';

    std::cout << "  scale_copy(base): (copies base, mutates the copy)\n";
    scale_copy(base);
    std::cout << "    base.sum() still=" << base.sum() << " (unchanged)\n";

    std::cout << "  scale_in_place(base): (mutates through reference)\n";
    scale_in_place(base);
    std::cout << "    base.sum() now=" << base.sum() << " (doubled)\n";

    std::cout << "  moving base into moved: (steals buffer)\n";
    Column moved = std::move(base);
    std::cout << "    moved.sum()=" << moved.sum()
              << " base.size()=" << base.size() << " (moved-from, empty)\n";
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 1: Value and Reference Semantics\n";
    std::cout << "  - Add operator+ that returns a new Column by value (RVO).\n";
    std::cout << "  - Add a self-move-assignment test and make it safe.\n";
    std::cout << "  - Delete the copy ops and observe which call sites break.\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution();
    return 0;
}
