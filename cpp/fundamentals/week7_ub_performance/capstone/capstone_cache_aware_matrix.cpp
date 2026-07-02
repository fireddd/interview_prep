#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <iostream>
#include <string>
#include <vector>

/*
Capstone: Cache-Aware Matrix Multiply
=====================================

This capstone ties the week together on one kernel: dense matrix multiply
C = A * B. The arithmetic is fixed (N^3 multiply-adds); only the *memory
access pattern* changes, and that alone moves the runtime by a large factor --
the whole point of Week 7.

We compare four implementations of the identical math:

  1. multiply_naive      -- textbook i,j,k loop. The innermost loop strides
                            down a column of B (B[k*N+j]), so every access is a
                            fresh cache line -> a miss storm as N grows.

  2. multiply_ikj        -- reorder loops to i,k,j. Now the inner loop streams
                            along a row of B contiguously, so the hardware
                            prefetcher works and lines are fully used. Same
                            result, far fewer misses -- a pure locality win.

  3. multiply_blocked    -- cache blocking (tiling). Work on BLOCK x BLOCK
                            sub-tiles that fit in L1/L2, maximizing reuse of
                            each loaded line before it is evicted. This is the
                            standard high-performance structure.

  4. AoS vs SoA scan     -- a separate mini-benchmark showing the same layout
                            lesson on a column reduction: struct-of-arrays keeps
                            the scanned field contiguous; array-of-structs drags
                            unused fields through cache.

Everything is timed with std::chrono::steady_clock. Absolute numbers depend on
your machine, cache sizes, and optimization level -- build at -O2 for a fair
picture -- but the *ordering* (naive slowest, blocked fastest; SoA beats AoS)
is the durable, mechanical-sympathy lesson.

HFT relevance: pricing, risk, and signal kernels are dominated by exactly this
kind of dense linear algebra. Knowing to reorder loops, tile for cache, and
choose SoA is the difference between a kernel that keeps up with the market and
one that falls behind.

Build:  g++ -std=c++20 -O2 capstone_cache_aware_matrix.cpp -o mm && ./mm
*/


namespace curriculum {

// Row-major NxN matrix stored flat for contiguous access.
struct Matrix {
    std::size_t n;
    std::vector<double> data;
    explicit Matrix(std::size_t n_) : n(n_), data(n_ * n_, 0.0) {}
    double& at(std::size_t r, std::size_t c) { return data[r * n + c]; }
    double at(std::size_t r, std::size_t c) const { return data[r * n + c]; }
};

// Deterministic fill so results are comparable across runs.
Matrix make_matrix(std::size_t n, double seed) {
    Matrix m(n);
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t j = 0; j < n; ++j)
            m.at(i, j) = std::sin(seed + static_cast<double>(i * 31 + j));
    return m;
}

// A cheap checksum so the optimizer cannot delete the work and we can confirm
// every implementation computed the SAME matrix.
double checksum(const Matrix& m) {
    double s = 0.0;
    for (double x : m.data) s += x;
    return s;
}

// --- 1. Naive i,j,k: inner loop strides down a column of B (cache-hostile) --
Matrix multiply_naive(const Matrix& A, const Matrix& B) {
    const std::size_t n = A.n;
    Matrix C(n);
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t j = 0; j < n; ++j) {
            double acc = 0.0;
            for (std::size_t k = 0; k < n; ++k)
                acc += A.at(i, k) * B.at(k, j);  // B[k*n+j]: column stride
            C.at(i, j) = acc;
        }
    return C;
}

// --- 2. i,k,j reorder: inner loop streams along a row of B (cache-friendly) -
Matrix multiply_ikj(const Matrix& A, const Matrix& B) {
    const std::size_t n = A.n;
    Matrix C(n);
    for (std::size_t i = 0; i < n; ++i)
        for (std::size_t k = 0; k < n; ++k) {
            const double a_ik = A.at(i, k);              // hoist the scalar
            for (std::size_t j = 0; j < n; ++j)
                C.at(i, j) += a_ik * B.at(k, j);         // contiguous in j
        }
    return C;
}

// --- 3. Cache-blocked (tiled): reuse each loaded tile before eviction -------
Matrix multiply_blocked(const Matrix& A, const Matrix& B, std::size_t block) {
    const std::size_t n = A.n;
    Matrix C(n);
    for (std::size_t ii = 0; ii < n; ii += block)
        for (std::size_t kk = 0; kk < n; kk += block)
            for (std::size_t jj = 0; jj < n; jj += block) {
                const std::size_t i_max = std::min(ii + block, n);
                const std::size_t k_max = std::min(kk + block, n);
                const std::size_t j_max = std::min(jj + block, n);
                for (std::size_t i = ii; i < i_max; ++i)
                    for (std::size_t k = kk; k < k_max; ++k) {
                        const double a_ik = A.at(i, k);
                        for (std::size_t j = jj; j < j_max; ++j)
                            C.at(i, j) += a_ik * B.at(k, j);
                    }
            }
    return C;
}

// Time a multiply, returning microseconds and reporting the checksum.
template <class Fn>
long long time_mult(const char* label, Fn&& fn, double& out_checksum) {
    auto t0 = std::chrono::steady_clock::now();
    Matrix C = fn();
    auto t1 = std::chrono::steady_clock::now();
    out_checksum = checksum(C);
    long long us =
        std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count();
    std::cout << "  " << label << ": " << us << " us  checksum=" << out_checksum
              << '\n';
    return us;
}

void run_matrix_benchmark() {
    std::cout << "Matrix multiply: same math, different memory access\n";
    const std::size_t n = 256;      // 256x256 doubles = 512 KiB per matrix
    const std::size_t block = 64;   // tile chosen to fit comfortably in L1/L2
    Matrix A = make_matrix(n, 1.0);
    Matrix B = make_matrix(n, 2.0);
    std::cout << "  N=" << n << "  block=" << block << "\n";

    double cs_naive = 0, cs_ikj = 0, cs_blocked = 0;
    time_mult("naive   (i,j,k)", [&] { return multiply_naive(A, B); }, cs_naive);
    time_mult("reorder (i,k,j)", [&] { return multiply_ikj(A, B); }, cs_ikj);
    time_mult("blocked (tiled)", [&] { return multiply_blocked(A, B, block); },
              cs_blocked);

    const double eps = 1e-6;
    bool same = std::abs(cs_naive - cs_ikj) < eps &&
                std::abs(cs_naive - cs_blocked) < eps;
    std::cout << "  all three agree (identical result)? " << std::boolalpha
              << same << '\n';
}

// --- 4. AoS vs SoA column reduction ----------------------------------------
struct QuoteAoS {
    double price;
    double size;
    long venue;
};

double sum_price_aos(const std::vector<QuoteAoS>& v) {
    double s = 0.0;
    for (const auto& q : v) s += q.price;  // drags size+venue into cache
    return s;
}

struct QuotesSoA {
    std::vector<double> price;
    std::vector<double> size;
    std::vector<long> venue;
};

double sum_price_soa(const QuotesSoA& v) {
    double s = 0.0;
    for (double p : v.price) s += p;       // dense; full cache-line utilization
    return s;
}

void run_layout_benchmark() {
    std::cout << "\nAoS vs SoA: scanning one column of a quote table\n";
    const std::size_t n = 2'000'000;
    std::vector<QuoteAoS> aos(n);
    QuotesSoA soa;
    soa.price.resize(n);
    soa.size.resize(n);
    soa.venue.resize(n);
    for (std::size_t i = 0; i < n; ++i) {
        double p = static_cast<double>(i) * 0.5;
        aos[i] = {p, 1.0, 0};
        soa.price[i] = p;
    }

    auto t0 = std::chrono::steady_clock::now();
    volatile double sa = sum_price_aos(aos);
    auto t1 = std::chrono::steady_clock::now();
    volatile double ss = sum_price_soa(soa);
    auto t2 = std::chrono::steady_clock::now();

    std::cout << "  AoS price-sum: "
              << std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count()
              << " us  (sum=" << sa << ")\n";
    std::cout << "  SoA price-sum: "
              << std::chrono::duration_cast<std::chrono::microseconds>(t2 - t1).count()
              << " us  (sum=" << ss << ")\n";
    std::cout << "  SoA touches only contiguous price bytes -> fewer lines read.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: Cache-Aware Matrix Multiply\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::run_matrix_benchmark();
    curriculum::run_layout_benchmark();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Identical arithmetic; the access pattern sets the runtime.\n";
    std::cout << "  2. i,k,j beats i,j,k by streaming B's rows instead of columns.\n";
    std::cout << "  3. Blocking/tiling reuses each loaded tile before eviction.\n";
    std::cout << "  4. SoA beats AoS for column scans by using full cache lines.\n";
    std::cout << "  5. Build at -O2 and measure -- ordering is stable, absolute\n";
    std::cout << "     numbers are machine- and cache-size-dependent.\n";
    return 0;
}
