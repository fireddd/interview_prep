#include <chrono>
#include <cstdio>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <utility>
#include <vector>

using namespace std::chrono_literals;

/*
Capstone: A Scoped Resource Library
===================================

This capstone assembles the week's ideas into a small, reusable library of RAII
wrappers. Each type demonstrates a specific ownership discipline:

    ScopeGuard    - Rule of Five, move-only; runs a deferred action unless dismissed.
    FileHandle    - Rule of Zero via unique_ptr + custom deleter; owns a C FILE*.
    LatencyScope  - RAII timing bracket; reports elapsed nanoseconds on destruction.
    UniqueFd      - a move-only handle wrapper (Rule of Five) over an int "fd".

Design themes:
    - Prefer the Rule of Zero (FileHandle) when a member already manages the
      resource; write the Rule of Five (UniqueFd, ScopeGuard) only for a raw handle.
    - Every wrapper is move-only: ownership transfers, never duplicates.
    - Release happens in the destructor on every exit path, exceptions included.

Extend it by adding: a SocketHandle, a MmapRegion, a pool-backed deleter, and
unit tests that assert release runs exactly once under exceptions.
*/


namespace scoped {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// --- ScopeGuard: Rule of Five, move-only deferred action -------------------
template <typename F>
class ScopeGuard {
public:
    explicit ScopeGuard(F action) : action_(std::move(action)), active_(true) {}
    ~ScopeGuard() { if (active_) action_(); }

    ScopeGuard(ScopeGuard&& o) noexcept
        : action_(std::move(o.action_)), active_(o.active_) { o.active_ = false; }
    ScopeGuard(const ScopeGuard&) = delete;
    ScopeGuard& operator=(const ScopeGuard&) = delete;
    ScopeGuard& operator=(ScopeGuard&&) = delete;

    void dismiss() noexcept { active_ = false; }
private:
    F action_;
    bool active_;
};

template <typename F>
ScopeGuard<F> make_guard(F f) { return ScopeGuard<F>(std::move(f)); }

// --- FileHandle: Rule of Zero via unique_ptr + custom deleter --------------
// The unique_ptr member gives us move-only semantics and a correct destructor
// for free, so we declare NONE of the special members ourselves.
class FileHandle {
public:
    FileHandle(const char* path, const char* mode)
        : file_(std::fopen(path, mode), &std::fclose) {
        if (!file_) throw std::runtime_error("FileHandle: fopen failed");
    }
    void write(const std::string& s) { std::fputs(s.c_str(), file_.get()); }
    std::FILE* get() const noexcept { return file_.get(); }
    // No user-declared special members: Rule of Zero (unique_ptr owns the FILE*).
private:
    std::unique_ptr<std::FILE, int (*)(std::FILE*)> file_;
};

// --- LatencyScope: RAII timing bracket -------------------------------------
class LatencyScope {
public:
    explicit LatencyScope(std::string label, std::ostream& os = std::cout)
        : label_(std::move(label)), os_(os),
          start_(std::chrono::steady_clock::now()) {}
    ~LatencyScope() {
        auto elapsed = std::chrono::steady_clock::now() - start_;
        auto ns = std::chrono::duration_cast<std::chrono::nanoseconds>(elapsed).count();
        os_ << "  [latency] " << label_ << " took ~" << ns << " ns\n";
    }
    LatencyScope(const LatencyScope&) = delete;
    LatencyScope& operator=(const LatencyScope&) = delete;
private:
    std::string label_;
    std::ostream& os_;
    std::chrono::steady_clock::time_point start_;
};

// --- UniqueFd: Rule of Five, move-only handle over an int "fd" -------------
// Simulates a POSIX file descriptor. Real code would call ::close(fd_).
class UniqueFd {
public:
    UniqueFd() = default;
    explicit UniqueFd(int fd) : fd_(fd) {}

    ~UniqueFd() { close(); }

    UniqueFd(UniqueFd&& o) noexcept : fd_(o.fd_) { o.fd_ = -1; }
    UniqueFd& operator=(UniqueFd&& o) noexcept {
        if (this != &o) { close(); fd_ = o.fd_; o.fd_ = -1; }
        return *this;
    }
    UniqueFd(const UniqueFd&) = delete;
    UniqueFd& operator=(const UniqueFd&) = delete;

    int get() const noexcept { return fd_; }
    bool valid() const noexcept { return fd_ >= 0; }
    int release() noexcept { int t = fd_; fd_ = -1; return t; }

private:
    void close() {
        if (fd_ >= 0) {
            std::cout << "  UniqueFd closing fd=" << fd_ << '\n';
            fd_ = -1;  // ::close(fd_) in real code
        }
    }
    int fd_ = -1;
};

}  // namespace scoped


// ---------------------------------------------------------------------------
namespace demo {

void demo_scope_guard() {
    std::cout << "Demo: ScopeGuard defers cleanup, dismiss() cancels it\n";
    {
        auto g = scoped::make_guard([] { std::cout << "  guard: rollback ran\n"; });
        std::cout << "  work failed -> let guard roll back\n";
    }
    {
        auto g = scoped::make_guard([] { std::cout << "  guard: SHOULD NOT PRINT\n"; });
        std::cout << "  work committed -> dismiss guard\n";
        g.dismiss();
    }
}

void demo_file_handle() {
    std::cout << "Demo: FileHandle (Rule of Zero) owns a FILE* via unique_ptr\n";
    const char* path = "/tmp/capstone_scoped_demo.txt";
    {
        scoped::FileHandle fh(path, "w");
        fh.write("scoped resource library\n");
        std::cout << "  wrote to file; closes automatically at scope end\n";
    }
    std::remove(path);
}

void demo_latency_scope() {
    std::cout << "Demo: LatencyScope times a block via RAII\n";
    scoped::LatencyScope scope("hot_path");
    volatile long sink = 0;
    for (int i = 0; i < 100000; ++i) sink += i;  // pretend work
    (void)sink;
}

void demo_unique_fd() {
    std::cout << "Demo: UniqueFd (Rule of Five) transfers ownership by move\n";
    scoped::UniqueFd a(3);
    scoped::UniqueFd b = std::move(a);            // move ctor
    std::cout << "  after move: a.valid=" << std::boolalpha << a.valid()
              << " b.get=" << b.get() << '\n';
    scoped::UniqueFd c(7);
    c = std::move(b);                             // move assign: closes 7, adopts 3
    std::cout << "  after move-assign: c.get=" << c.get() << '\n';
    // c closes fd=3 at scope end; a and b are empty (-1).
}

}  // namespace demo


int main() {
    std::cout << "Capstone: A Scoped Resource Library\n";
    std::cout << std::string(72, '=') << "\n";
    scoped::print_topics({
        "ScopeGuard: move-only deferred action (Rule of Five)",
        "FileHandle: FILE* ownership via unique_ptr (Rule of Zero)",
        "LatencyScope: RAII timing bracket",
        "UniqueFd: move-only handle wrapper (Rule of Five)"
    });
    demo::demo_scope_guard();
    demo::demo_file_handle();
    demo::demo_latency_scope();
    demo::demo_unique_fd();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Each wrapper binds one resource to one stack object; the destructor\n"
                 "     releases it deterministically on every exit path.\n";
    std::cout << "  2. Reach for the Rule of Zero (FileHandle) when a member already owns the\n"
                 "     resource; write the Rule of Five only for a raw handle (UniqueFd).\n";
    std::cout << "  3. Move-only types transfer ownership without duplicating it, so the\n"
                 "     resource is released exactly once.\n";
    std::cout << "  4. ScopeGuard turns 'undo unless committed' into an RAII pattern; dismiss()\n"
                 "     is the commit.\n";
    std::cout << "  5. HFT: LatencyScope and lock guards live naturally at scope boundaries,\n"
                 "     giving measurement and safety with zero hot-path branches.\n";
    return 0;
}
