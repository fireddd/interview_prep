#include <cassert>
#include <cstddef>
#include <cstdio>
#include <vector>

/*
Solution - Day 21: Sequence Containers
======================================
Complete, working implementation of the drop-oldest ring buffer.
*/


namespace curriculum {

// A drop-oldest ring buffer with a single up-front allocation.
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
