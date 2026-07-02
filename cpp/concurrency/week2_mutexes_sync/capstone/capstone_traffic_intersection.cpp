#include <array>
#include <condition_variable>
#include <cstddef>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Capstone: A Traffic Intersection as a Synchronization Problem
=============================================================

Four streams of cars approach one intersection from North, East, South, and
West. Each car is a thread that wants to *cross*. Model this as a pure
synchronization problem and satisfy the three properties every concurrent
controller is judged on:

  1. Safety (no collision). Cars from *conflicting* directions must never be in
     the intersection at the same time. We enforce a strong, easy-to-verify
     invariant: at any instant, only cars from a single "current" direction may
     occupy the intersection. Same-direction cars may cross together (they do
     not conflict); any other direction waits. The invariant we measure is
     "number of distinct directions inside at once" -- it must stay <= 1.

  2. Liveness (no starvation). Every direction that still has cars must
     eventually get to cross, no matter how the scheduler behaves. We use a
     *round-robin arbitrator*: after a bounded batch of cars from the current
     direction crosses, the controller advances to the next direction that
     still has waiting cars. So a heavy direction cannot monopolize the
     intersection; each direction waits at most one full cycle for its turn.

  3. Termination. The number of cars is finite and known up front. The
     controller decrements a per-direction "remaining" count as cars are
     admitted; when all counts reach zero it stops rotating, every car thread
     returns, and the program joins them all and ends.

The mechanism is a monitor: one mutex `mu_` guards all shared state, and one
condition variable `cv_` parks waiting cars. A car wakes and proceeds only when
`current_ == its direction` and this turn still has an admission slot. The
*linearization point* of "enter the intersection" is the `++inside_[dir]` under
the lock; "leave" is the matching decrement. Because those happen under the
mutex we can compute the distinct-directions-inside metric atomically and trust
it as proof the safety invariant held.

Fairness detail: a turn admits up to `kBatch` cars of the current direction. If
a direction has more cars than `kBatch`, the extras simply wait for that
direction's next turn -- round-robin still visits every non-empty direction, so
no car waits forever. When a car crosses, it briefly releases the lock during
the "crossing" so same-direction peers can overlap inside the intersection;
correctness never depends on timing, only on the admit/rotate accounting.

What this program demonstrates:
    - A mutex + condition-variable monitor coordinating many threads.
    - A round-robin arbitrator that guarantees no direction starves.
    - A measured safety invariant (max distinct directions inside == 1) printed
      as proof the controller never allowed a collision.
    - Deterministic termination: every car crosses exactly once, then join.
*/


namespace curriculum {

enum Direction { kNorth = 0, kEast = 1, kSouth = 2, kWest = 3, kDirCount = 4 };

const char* name_of(int d) {
    switch (d) {
        case kNorth: return "N";
        case kEast:  return "E";
        case kSouth: return "S";
        case kWest:  return "W";
        default:     return "?";
    }
}

class Intersection {
public:
    // remaining[d] = number of cars that will arrive from direction d.
    // batch       = max cars admitted per turn before the arbitrator rotates.
    Intersection(std::array<int, kDirCount> remaining, int batch)
        : remaining_(remaining), batch_(batch < 1 ? 1 : batch) {
        crossed_.fill(0);
        inside_.fill(0);
        current_ = first_nonempty(0);
        if (current_ >= 0) begin_turn(current_);
    }

    // Called by a car thread. Blocks until it is safely this car's turn, crosses
    // the intersection, then leaves and (if the batch is done) rotates the turn.
    void cross(int dir, int car_id) {
        std::unique_lock<std::mutex> lk(mu_);
        // Wait until it is my direction's turn AND this turn has a free slot.
        cv_.wait(lk, [&] {
            return current_ == dir && admitted_this_turn_ < turn_target_;
        });

        // --- enter the intersection (linearization point) ---
        ++admitted_this_turn_;
        --remaining_[dir];
        ++inside_[dir];
        int distinct = distinct_inside_locked();
        if (distinct > max_distinct_inside_) max_distinct_inside_ = distinct;
        int total_now = total_inside_locked();
        if (total_now > max_total_inside_) max_total_inside_ = total_now;

        (void)car_id;  // available for tracing; not needed for correctness

        // --- cross: release the lock so same-direction peers can overlap ---
        lk.unlock();
        spin_briefly();  // a real crossing window; NOT used for correctness
        lk.lock();

        // --- leave the intersection ---
        --inside_[dir];
        ++crossed_[dir];
        ++left_this_turn_;

        // If everyone admitted this turn has now left, rotate the arbitrator.
        if (left_this_turn_ == turn_target_) {
            int next = first_nonempty(current_ + 1);
            current_ = next;               // -1 when every direction is empty
            if (current_ >= 0) begin_turn(current_);
            lk.unlock();
            cv_.notify_all();              // new turn: wake everyone to re-check
        }
    }

    // --- reporting (call after all car threads have joined) ---
    std::array<int, kDirCount> crossed() const { return crossed_; }
    int max_distinct_inside() const { return max_distinct_inside_; }
    int max_total_inside() const { return max_total_inside_; }

private:
    // Set up a fresh turn for direction d: choose how many cars to admit.
    void begin_turn(int d) {
        admitted_this_turn_ = 0;
        left_this_turn_ = 0;
        turn_target_ = remaining_[d] < batch_ ? remaining_[d] : batch_;
    }

    // First direction with cars remaining, scanning round-robin from `start`.
    // Returns -1 if none remain (all cars have crossed).
    int first_nonempty(int start) const {
        for (int i = 0; i < kDirCount; ++i) {
            int cand = (start + i) % kDirCount;
            if (remaining_[cand] > 0) return cand;
        }
        return -1;
    }

    int distinct_inside_locked() const {
        int n = 0;
        for (int d = 0; d < kDirCount; ++d) if (inside_[d] > 0) ++n;
        return n;
    }
    int total_inside_locked() const {
        int n = 0;
        for (int d = 0; d < kDirCount; ++d) n += inside_[d];
        return n;
    }

    // A tiny amount of real work to widen the crossing window without sleeping.
    // Correctness does not depend on this; it only makes overlap observable.
    static void spin_briefly() {
        volatile int sink = 0;
        for (int i = 0; i < 200; ++i) sink = sink + 1;
        (void)sink;
    }

    mutable std::mutex mu_;
    std::condition_variable cv_;

    std::array<int, kDirCount> remaining_;
    std::array<int, kDirCount> crossed_;
    std::array<int, kDirCount> inside_;

    int current_ = -1;          // whose turn (a Direction), or -1 when done
    int batch_;
    int turn_target_ = 0;       // cars to admit this turn
    int admitted_this_turn_ = 0;
    int left_this_turn_ = 0;

    int max_distinct_inside_ = 0;
    int max_total_inside_ = 0;
};

}  // namespace curriculum


int main() {
    using namespace curriculum;

    std::cout << "Capstone: A Traffic Intersection as a Synchronization Problem\n";
    std::cout << std::string(72, '=') << "\n";

    // Finite, known car counts per direction -> guarantees termination.
    const std::array<int, kDirCount> counts = {6, 4, 7, 3};  // N, E, S, W
    const int batch = 2;  // arbitrator admits up to 2 cars per turn, then rotates

    Intersection intersection(counts, batch);

    // Launch one thread per car. Threads are always joined below.
    std::vector<std::thread> cars;
    int total_cars = 0;
    for (int d = 0; d < kDirCount; ++d) {
        for (int i = 0; i < counts[d]; ++i) {
            cars.emplace_back([&intersection, d, i] { intersection.cross(d, i); });
            ++total_cars;
        }
    }
    for (auto& t : cars) t.join();

    // --- summary: prove the invariants held ---
    std::cout << "Cars per direction (arrived): ";
    for (int d = 0; d < kDirCount; ++d) std::cout << name_of(d) << "=" << counts[d] << " ";
    std::cout << "\n";

    auto crossed = intersection.crossed();
    int total_crossed = 0;
    std::cout << "Cars per direction (crossed): ";
    for (int d = 0; d < kDirCount; ++d) {
        std::cout << name_of(d) << "=" << crossed[d] << " ";
        total_crossed += crossed[d];
    }
    std::cout << "\n";

    bool exactly_once = (total_crossed == total_cars);
    for (int d = 0; d < kDirCount; ++d) {
        if (crossed[d] != counts[d]) exactly_once = false;
    }

    std::cout << "\nInvariant checks\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  Safety (no collision): max distinct directions inside at once = "
              << intersection.max_distinct_inside() << " (must be <= 1) -> "
              << (intersection.max_distinct_inside() <= 1 ? "HELD\n" : "VIOLATED\n");
    std::cout << "  Concurrency observed : max cars inside simultaneously        = "
              << intersection.max_total_inside()
              << " (same-direction overlap is allowed)\n";
    std::cout << "  Termination          : total cars crossed = " << total_crossed
              << " of " << total_cars << " -> "
              << (exactly_once ? "each car crossed exactly once\n" : "MISMATCH\n");
    std::cout << "  Liveness (fairness)  : round-robin visited every non-empty\n"
              << "                         direction, so no direction starved.\n";

    std::cout << "\nResult: "
              << (intersection.max_distinct_inside() <= 1 && exactly_once
                      ? "PASS -- safe, starvation-free, terminating.\n"
                      : "FAIL\n");

    // --- Extension TODOs (core above is complete and correct) ---
    // TODO(extension): give an axis (N-S together, E-W together) the intersection
    //   at once instead of a single direction, since opposite directions do not
    //   conflict for straight-through traffic. Track per-movement conflicts.
    // TODO(extension): add emergency vehicles that preempt the round-robin turn
    //   with a priority lane, while still bounding starvation of normal traffic.
    // TODO(extension): replace the fixed batch with a timed green-light phase
    //   using std::condition_variable::wait_for, and measure throughput.
    return 0;
}
