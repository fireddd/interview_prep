#include <functional>
#include <iostream>
#include <string>
#include <vector>

/*
Day 49: The Saga Pattern (Orchestration Style)
==============================================

You have a business operation that must touch several independent services:
settle a trade by (1) reserving cash from a funds service, (2) reserving shares
from an inventory service, then (3) confirming the order in an order service.
On a single database you would wrap all three in one ACID transaction: either
everything commits or a ROLLBACK erases everything. But these are *separate*
services with *separate* databases. There is no shared transaction log to roll
back, and no lock you can hold across all three without killing availability.

The textbook fix is a distributed two-phase commit (2PC): a coordinator asks
every participant to PREPARE (lock and vote), and only when all vote yes does it
send COMMIT. The problem is that 2PC holds locks across the network for the
whole protocol, and if the coordinator dies after PREPARE the participants are
stuck holding locks indefinitely -- a blocking protocol that trades away
availability. In an always-on system (payments, order flow) that is unacceptable.

A *saga* takes the opposite trade. Instead of one atomic transaction, it runs a
sequence of small *local* transactions, each of which commits immediately in its
own service. Atomicity across the whole sequence is no longer guaranteed by the
database -- you reconstruct it yourself. Every forward step is paired with a
*compensating action*: a semantically-inverse local transaction that undoes the
effect of a step that already committed (release the funds you reserved, release
the inventory, cancel the order). If step k fails, the coordinator walks
*backwards* from k-1 to 0, running each completed step's compensation, until the
system is back to a consistent all-undone state. You trade strict atomicity for
availability and get *eventual* consistency: the system is never globally locked,
and it always ends either fully-committed or fully-compensated.

This file builds an *orchestration*-style saga: one central `SagaCoordinator`
object explicitly drives the sequence and the rollback. (The alternative,
*choreography*, has each service emit an event that triggers the next with no
central brain -- less coupling, but failure handling is smeared across services
and hard to see. Orchestration keeps the failure logic in one auditable place,
which is why it dominates in practice.) NOTE: this is an in-process *simulation*.
The "services" are plain objects and lambdas, there are no sockets or real
transactions, and execution is deterministic and single-threaded so you can read
the exact order of forward and compensating calls. The *algorithm* -- run
forward, on failure compensate completed steps in reverse -- is the real thing.

What you will be able to do after this lesson:
    - Model a saga step as a {forward, compensation} pair of std::function.
    - Implement a coordinator that commits on success and, on a step failure,
      runs the completed steps' compensations in strict reverse order.
    - Explain why a saga gives up atomicity to keep availability, and when that
      beats a blocking 2PC.
    - Say why compensating actions must be idempotent and retryable.

Interview checkpoints:
    - "What is the saga pattern, and when do you use compensating transactions
      instead of a distributed two-phase commit?"
    - "Contrast orchestration vs choreography: failure-visibility and coupling."
    - "A compensating action itself fails during rollback -- how do you design it
      to be idempotent and retryable so a retry is safe?"
    - "Why can't you rely on ACID across microservices? Show how a saga trades
      atomicity for availability."
*/


namespace curriculum {

// --- The domain state the saga mutates ---------------------------------------
// In a real system each field lives in a different service's database. Here it
// is one struct so we can inspect the whole world before and after a saga and
// assert the rollback truly restored it.
struct Ledger {
    long cash_available    = 10'000;  // funds service: spendable balance
    long cash_reserved     = 0;       // funds service: held for in-flight trades
    long shares_available  = 500;     // inventory service: sellable shares
    long shares_reserved   = 0;       // inventory service: held for in-flight trades
    bool order_confirmed   = false;   // order service: is the trade booked?

    bool operator==(const Ledger& o) const {
        return cash_available == o.cash_available &&
               cash_reserved == o.cash_reserved &&
               shares_available == o.shares_available &&
               shares_reserved == o.shares_reserved &&
               order_confirmed == o.order_confirmed;
    }
};

std::ostream& operator<<(std::ostream& os, const Ledger& l) {
    os << "{cash: " << l.cash_available << " avail / " << l.cash_reserved
       << " held, shares: " << l.shares_available << " avail / "
       << l.shares_reserved << " held, order_confirmed="
       << (l.order_confirmed ? "true" : "false") << "}";
    return os;
}

// --- A saga step: a forward local transaction and its compensation ------------
// forward() returns true if the local transaction committed, false if it failed.
// compensate() undoes a forward() that ALREADY committed. It must be safe to
// call even if reality is fuzzy (see the idempotency note in demo 3): applying
// it twice must leave the same state as applying it once.
struct Step {
    std::string name;
    std::function<bool()> forward;
    std::function<void()> compensate;
};

// --- The orchestrator ---------------------------------------------------------
// Runs steps in order. On the first forward() that returns false, it walks the
// already-completed steps in REVERSE and calls each compensation, then reports
// failure. Returns true only if every step committed.
class SagaCoordinator {
public:
    struct Result {
        bool committed = false;      // did the whole saga succeed?
        int failed_index = -1;       // which step's forward() failed (-1 if none)
        std::vector<std::string> forward_log;
        std::vector<std::string> compensation_log;
    };

    explicit SagaCoordinator(std::vector<Step> steps) : steps_(std::move(steps)) {}

    Result run() {
        Result r;
        for (int i = 0; i < static_cast<int>(steps_.size()); ++i) {
            const Step& s = steps_[i];
            std::cout << "  -> forward: " << s.name << " ... ";
            if (s.forward()) {
                std::cout << "committed\n";
                r.forward_log.push_back(s.name);
                continue;
            }
            // Step i failed. Its own local transaction did NOT commit, so it
            // needs no compensation. Undo the committed steps 0..i-1 in reverse.
            std::cout << "FAILED\n";
            r.failed_index = i;
            for (int j = i - 1; j >= 0; --j) {
                std::cout << "  <- compensate: " << steps_[j].name << '\n';
                steps_[j].compensate();
                r.compensation_log.push_back(steps_[j].name);
            }
            r.committed = false;
            return r;
        }
        r.committed = true;
        return r;
    }

private:
    std::vector<Step> steps_;
};

// Build the three trade-settlement steps against a given ledger. `funds` and
// `units` are the amounts to move; the *_ok flags let each demo force a chosen
// leg to fail, so we can exercise both the happy and the rollback path.
std::vector<Step> make_trade_saga(Ledger& L, long funds, long units,
                                  bool funds_ok, bool inventory_ok,
                                  bool confirm_ok) {
    return {
        Step{
            "reserve funds",
            [&L, funds, funds_ok] {
                if (!funds_ok || L.cash_available < funds) return false;
                L.cash_available -= funds;
                L.cash_reserved  += funds;
                return true;
            },
            [&L, funds] {  // release funds
                L.cash_reserved  -= funds;
                L.cash_available += funds;
            }},
        Step{
            "reserve inventory",
            [&L, units, inventory_ok] {
                if (!inventory_ok || L.shares_available < units) return false;
                L.shares_available -= units;
                L.shares_reserved  += units;
                return true;
            },
            [&L, units] {  // release inventory
                L.shares_reserved  -= units;
                L.shares_available += units;
            }},
        Step{
            "confirm order",
            [&L, confirm_ok] {
                if (!confirm_ok) return false;
                L.order_confirmed = true;
                return true;
            },
            [&L] {  // cancel order
                L.order_confirmed = false;
            }},
    };
}

// --- Demo 1: the success path -- every step commits, no compensation runs ------
void demo_success_path() {
    std::cout << "Demo 1: success path -- all three legs commit, zero rollback\n";
    Ledger L;
    const Ledger before = L;
    std::cout << "  before: " << before << '\n';

    SagaCoordinator saga(make_trade_saga(L, /*funds=*/2'000, /*units=*/100,
                                         /*funds_ok=*/true, /*inventory_ok=*/true,
                                         /*confirm_ok=*/true));
    auto r = saga.run();

    std::cout << "  after:  " << L << '\n';
    std::cout << "  committed=" << std::boolalpha << r.committed
              << ", compensations run=" << r.compensation_log.size() << '\n';
    // Expect: 2000 moved cash_available->reserved, 100 shares moved, order booked.
    const bool committed_correctly =
        r.committed && r.compensation_log.empty() &&
        L.cash_reserved == 2'000 && L.shares_reserved == 100 &&
        L.order_confirmed && !(L == before);
    std::cout << "  -> " << (committed_correctly
        ? "OK: state reflects a fully committed trade, nothing undone\n"
        : "MISMATCH\n");
}

// --- Demo 2: the failure path -- last step fails, everything rolls back --------
void demo_failure_rollback() {
    std::cout << "Demo 2: failure path -- 'confirm order' fails, reverse rollback\n";
    Ledger L;
    const Ledger before = L;
    std::cout << "  before: " << before << '\n';

    // Legs 1 and 2 commit; leg 3 (confirm order) fails.
    SagaCoordinator saga(make_trade_saga(L, /*funds=*/2'000, /*units=*/100,
                                         /*funds_ok=*/true, /*inventory_ok=*/true,
                                         /*confirm_ok=*/false));
    auto r = saga.run();

    std::cout << "  after:  " << L << '\n';
    std::cout << "  committed=" << std::boolalpha << r.committed
              << ", failed at step index=" << r.failed_index << '\n';
    std::cout << "  compensations ran in order: ";
    for (const auto& name : r.compensation_log) std::cout << '[' << name << "] ";
    std::cout << '\n';

    // The two committed steps must be undone, newest-first: release inventory
    // (step 2) BEFORE release funds (step 1). And the world must equal 'before'.
    const bool reverse_order =
        r.compensation_log.size() == 2 &&
        r.compensation_log[0] == "reserve inventory" &&
        r.compensation_log[1] == "reserve funds";
    std::cout << "  -> " << ((L == before) && reverse_order && !r.committed
        ? "OK: state restored to initial, compensations ran newest-first\n"
        : "MISMATCH\n");
}

// --- Demo 3: a middle step fails -- only earlier steps compensate --------------
// Here leg 2 (reserve inventory) fails. Only leg 1 committed, so only leg 1 is
// compensated; leg 3 never ran and needs no undo. This is the general rule:
// compensate exactly the prefix of steps that committed, in reverse.
void demo_middle_failure() {
    std::cout << "Demo 3: middle step fails -- compensate only the committed prefix\n";
    Ledger L;
    const Ledger before = L;

    SagaCoordinator saga(make_trade_saga(L, /*funds=*/2'000, /*units=*/100,
                                         /*funds_ok=*/true, /*inventory_ok=*/false,
                                         /*confirm_ok=*/true));
    auto r = saga.run();

    std::cout << "  failed at step index=" << r.failed_index
              << ", compensations run=" << r.compensation_log.size() << '\n';
    const bool only_funds_undone =
        r.compensation_log.size() == 1 &&
        r.compensation_log[0] == "reserve funds";
    std::cout << "  -> " << ((L == before) && only_funds_undone && !r.committed
        ? "OK: only 'reserve funds' compensated, state back to initial\n"
        : "MISMATCH\n");

    // Why compensations must be idempotent + retryable: in a real distributed
    // saga the coordinator may crash mid-rollback, or a compensation call may
    // time out with an unknown outcome, forcing a retry. If "release funds" is
    // written to converge on a known state rather than blindly repeat a raw
    // mutation, running it twice is harmless. Design every compensation so that
    // applying it once or five times lands on the same final state.
    std::cout << "  (compensations must be idempotent: a crashed coordinator may\n"
                 "   re-run them, so applying twice must equal applying once.)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 49: The Saga Pattern (Orchestration Style)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_success_path();
    std::cout << '\n';
    curriculum::demo_failure_rollback();
    std::cout << '\n';
    curriculum::demo_middle_failure();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A saga replaces one cross-service ACID transaction with a sequence\n"
        "     of local transactions, each with a compensating action that undoes\n"
        "     it. You rebuild atomicity in application code, not the database.\n"
        "  2. On a step failure, compensate the ALREADY-COMMITTED steps in strict\n"
        "     REVERSE order; the failed step didn't commit, so it needs no undo.\n"
        "  3. Saga vs 2PC: 2PC holds locks across the network and blocks if the\n"
        "     coordinator dies; a saga never holds global locks -- it trades\n"
        "     strict atomicity for availability and eventual consistency.\n"
        "  4. Orchestration puts failure/rollback logic in one central, auditable\n"
        "     coordinator; choreography spreads it across event handlers (looser\n"
        "     coupling, harder-to-see failure paths).\n"
        "  5. Compensations must be idempotent and retryable: a coordinator can\n"
        "     crash mid-rollback and re-run them, so applying once == applying N.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Garcia-Molina & Salem, SIGMOD 1987 (PDF) — the original "Sagas" paper:
//   long-lived transactions and compensating actions —
//   https://www.cs.cornell.edu/andru/cs711/2002fa/reading/sagas.pdf
// - microservices.io — "Saga pattern" — orchestration vs choreography and the
//   failure/compensation model —
//   https://microservices.io/patterns/data/saga.html
// =============================================================================
