# Line Sweep, Intervals & Ordered Structures

**Sub-patterns to be fluent in:** difference array / `+1` at start, `-1` at end,
then prefix sum · event sorting with the right tie-break (end before start, or
not) · heap-of-ends for "minimum rooms" · `sortedcontainers.SortedList` (and
knowing what to do when it isn't available — BIT over compressed coordinates,
two heaps, or `bisect` on a list) · two-heaps for a running median · interval
map (`dict`/`SortedDict` of disjoint ranges) for assign-range problems.

## Intervals

- [ ] [56. Merge Intervals](https://leetcode.com/problems/merge-intervals/) — Med — the baseline
- [ ] [57. Insert Interval](https://leetcode.com/problems/insert-interval/) — Med — three-phase scan
- [ ] [435. Non-overlapping Intervals](https://leetcode.com/problems/non-overlapping-intervals/) — Med — greedy by end time
- [ ] [452. Minimum Number of Arrows to Burst Balloons](https://leetcode.com/problems/minimum-number-of-arrows-to-burst-balloons/) — Med — same greedy, different wording
- [ ] [986. Interval List Intersections](https://leetcode.com/problems/interval-list-intersections/) — Med — two pointers
- [ ] [1229. Meeting Scheduler](https://leetcode.com/problems/meeting-scheduler/) — Med 🔒 — two-pointer intersection with a duration
- [ ] [759. Employee Free Time](https://leetcode.com/problems/employee-free-time/) — Hard 🔒 — merge k interval lists
- [ ] [352. Data Stream as Disjoint Intervals](https://leetcode.com/problems/data-stream-as-disjoint-intervals/) — Hard — ordered map of disjoint intervals
- [ ] [715. Range Module](https://leetcode.com/problems/range-module/) — Hard — interval map or lazy segment tree

## Sweep line

- [ ] [253. Meeting Rooms II](https://leetcode.com/problems/meeting-rooms-ii/) — Med 🔒 — **the sweep archetype**; heap version and event version
- [ ] [1094. Car Pooling](https://leetcode.com/problems/car-pooling/) — Med — difference array
- [ ] [1109. Corporate Flight Bookings](https://leetcode.com/problems/corporate-flight-bookings/) — Med — pure difference array
- [ ] [2251. Number of Flowers in Full Bloom](https://leetcode.com/problems/number-of-flowers-in-full-bloom/) — Hard — sort starts and ends separately, binary search per person
- [ ] [1943. Describe the Painting](https://leetcode.com/problems/describe-the-painting/) — Med — sweep with sum deltas
- [ ] [2158. Amount of New Area Painted Each Day](https://leetcode.com/problems/amount-of-new-area-painted-each-day/) — Hard 🔒 — "paint once" via an ordered set of unpainted points
- [ ] [218. The Skyline Problem](https://leetcode.com/problems/the-skyline-problem/) — Hard — sweep + max-heap with lazy deletion
- [ ] [850. Rectangle Area II](https://leetcode.com/problems/rectangle-area-ii/) — Hard — sweep + covered-length segment tree
- [ ] [391. Perfect Rectangle](https://leetcode.com/problems/perfect-rectangle/) — Hard — corner-counting + area argument
- [ ] [732. My Calendar III](https://leetcode.com/problems/my-calendar-iii/) — Hard — sweep counter is the easy solution; lazy segment tree is the real one

## Ordered structures / heaps

- [ ] [295. Find Median from Data Stream](https://leetcode.com/problems/find-median-from-data-stream/) — Hard — two heaps
- [ ] [480. Sliding Window Median](https://leetcode.com/problems/sliding-window-median/) — Hard — two heaps with lazy deletion, or SortedList
- [ ] [220. Contains Duplicate III](https://leetcode.com/problems/contains-duplicate-iii/) — Hard — bucketing, or SortedList window
- [ ] [1675. Minimize Deviation in Array](https://leetcode.com/problems/minimize-deviation-in-array/) — Hard — normalize then shrink the max with a heap/SortedList
- [ ] [1606. Find Servers That Handled Most Number of Requests](https://leetcode.com/problems/find-servers-that-handled-most-number-of-requests/) — Hard — free-server SortedList + busy heap
- [ ] [2034. Stock Price Fluctuation](https://leetcode.com/problems/stock-price-fluctuation/) — Med — heaps with lazy deletion, or a multiset
- [ ] [502. IPO](https://leetcode.com/problems/ipo/) — Hard — sort by capital, heap by profit
- [ ] [1834. Single-Threaded CPU](https://leetcode.com/problems/single-threaded-cpu/) — Med — event-driven simulation with a heap
- [ ] [630. Course Schedule III](https://leetcode.com/problems/course-schedule-iii/) — Hard — greedy + max-heap swap-out (nothing to do with topo sort)
