#include <cstddef>
#include <iostream>
#include <string>
#include <vector>

/*
Exercise - Day 21: Sequence Containers
======================================

Problem:
    Implement a fixed-capacity ring buffer on top of std::vector (a common HFT
    building block: a bounded queue with no per-operation allocation). It must:
      - construct with a fixed capacity and reserve() exactly once,
      - push(x): overwrite the oldest element when full (drop-oldest policy),
      - to_vector(): return the logical contents oldest-to-newest.
    Then answer the invalidation quiz below.

Quiz:
Q1: Why does reserve(capacity) matter for a latency-sensitive ring buffer?
A1: it performs the single allocation up front so push() never reallocates,
    keeping every push O(1) with no malloc on the hot path.

Q2: After v.push_back() triggers a reallocation, what is the state of a pointer
    previously returned by v.data()?
A2: it dangles; the buffer moved, so all iterators/pointers/references are invalid.

Q3: When would you pick std::deque over std::vector for a queue?
A3: when you frequently push/pop at the FRONT, which is O(1) for deque but O(n)
    for vector; the tradeoff is deque is not contiguous.

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

// Reference solution: a drop-oldest ring buffer with a single up-front allocation.
class RingBuffer {
public:
    explicit RingBuffer(std::size_t capacity)
        : cap_(capacity), data_() {
        data_.reserve(capacity);                 // one allocation, ever
    }

    void push(int x) {
        if (data_.size() < cap_) {
            data_.push_back(x);                  // still filling
        } else {
            data_[head_] = x;                    // overwrite oldest in place
            head_ = (head_ + 1) % cap_;
        }
    }

    std::vector<int> to_vector() const {
        std::vector<int> out;
        out.reserve(data_.size());
        if (data_.size() < cap_) {               // not yet wrapped
            out = data_;
        } else {
            for (std::size_t i = 0; i < cap_; ++i)
                out.push_back(data_[(head_ + i) % cap_]);
        }
        return out;
    }

private:
    std::size_t cap_;
    std::size_t head_ = 0;                        // index of oldest element
    std::vector<int> data_;
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 21: Sequence Containers\n";
    std::cout << "  - Implement RingBuffer using vector::reserve (no realloc in push).\n";
    std::cout << "  - Add a variant backed by std::deque with O(1) push_front.\n";
    std::cout << "  - Trigger an iterator-invalidation bug, then fix it.\n";
}

void solution_demo() {
    curriculum::RingBuffer rb(3);
    for (int x : {1, 2, 3, 4, 5}) rb.push(x);    // 1,2 dropped -> {3,4,5}
    std::cout << "Reference solution demo:\n  ring contents:";
    for (int x : rb.to_vector()) std::cout << ' ' << x;
    std::cout << "\n  expected: 3 4 5\n";
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}
