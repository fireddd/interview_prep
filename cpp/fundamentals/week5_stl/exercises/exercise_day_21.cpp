#include <cassert>
#include <cstddef>
#include <cstdio>
#include <stdexcept>
#include <vector>

/*
Exercise - Day 21: Sequence Containers
======================================

Problem:
    Implement a fixed-capacity ring buffer on top of std::vector (a common HFT
    building block: a bounded queue with no per-operation allocation). It must:
      - construct with a fixed capacity and reserve() exactly once (in the ctor),
      - push(x): while not yet full, append; once full, OVERWRITE the oldest
        element in place (drop-oldest policy) and advance the head,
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

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

// A drop-oldest ring buffer with a single up-front allocation.
class RingBuffer {
public:
    explicit RingBuffer(std::size_t capacity)
        : cap_(capacity), data_() {
        // TODO(you): perform the single up-front allocation with reserve().
    }

    void push(int /*x*/) {
        // TODO(you): if not yet full (data_.size() < cap_) append with push_back;
        // otherwise overwrite data_[head_] in place and advance head_ modulo cap_.
        throw std::logic_error("not implemented");
    }

    std::vector<int> to_vector() const {
        // TODO(you): return logical contents oldest-to-newest. If not yet wrapped
        // (size < cap_) that is just data_; once wrapped, start at head_ and walk
        // cap_ elements modulo cap_.
        (void)cap_;
        (void)head_;
        return {};
    }

private:
    std::size_t cap_;
    std::size_t head_ = 0;                        // index of oldest element
    std::vector<int> data_;
};

}  // namespace curriculum


static void tests() {
    using curriculum::RingBuffer;

    // Empty buffer yields nothing.
    {
        RingBuffer rb(3);
        assert(rb.to_vector().empty());
    }

    // Partial fill preserves insertion order.
    {
        RingBuffer rb(3);
        rb.push(1);
        rb.push(2);
        assert((rb.to_vector() == std::vector<int>{1, 2}));
    }

    // Exactly full, not yet wrapped.
    {
        RingBuffer rb(3);
        rb.push(1);
        rb.push(2);
        rb.push(3);
        assert((rb.to_vector() == std::vector<int>{1, 2, 3}));
    }

    // Overflow drops oldest: 1,2 dropped -> {3,4,5}.
    {
        RingBuffer rb(3);
        for (int x : {1, 2, 3, 4, 5}) rb.push(x);
        assert((rb.to_vector() == std::vector<int>{3, 4, 5}));
    }

    // Capacity 1 always holds only the newest element.
    {
        RingBuffer rb(1);
        rb.push(7);
        rb.push(8);
        rb.push(9);
        assert((rb.to_vector() == std::vector<int>{9}));
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
