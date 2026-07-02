#include <cassert>
#include <cstdio>
#include <functional>
#include <string>
#include <vector>

/*
Exercise - Day 49: The Saga Pattern (Orchestration Style)
=========================================================

This is an in-process SIMULATION of a distributed saga: the "services" are
plain fields of one `Ledger` struct and the steps are lambdas. There are no
sockets or real transactions. Execution is deterministic and single-threaded.
The algorithm you implement is the real one.

Problem:
    Implement

        bool run_saga(std::vector<Step>& steps, Ledger& state);

    that drives a trade-settlement saga:
      - Execute each step's forward() in order.
      - If EVERY forward() returns true, the saga committed: return true.
      - If some step's forward() returns false, that step did NOT commit (so it
        needs no undo). Roll back by calling compensate() on the steps that DID
        commit, in strict REVERSE order (newest committed step first), then
        return false.

    The tests assert:
      - success path: run_saga returns true and the ledger equals the committed
        state (funds/shares reserved, order confirmed);
      - rollback path: run_saga returns false and the ledger is byte-for-byte
        equal to its initial state (every committed step was compensated);
      - reverse order: compensations run newest-committed-first.

Quiz (answer these before you code -- they are the interview):
Q1: When do you choose a saga with compensating transactions over a distributed
    two-phase commit (2PC)?
A1: When you cannot afford a blocking protocol. 2PC holds locks across all
    participants for the whole PREPARE->COMMIT window and stalls indefinitely if
    the coordinator dies after PREPARE. A saga uses independent local commits and
    compensations, holds no global lock, and stays available -- at the cost of
    strict atomicity (you get eventual consistency instead).

Q2: What exactly is a "compensating transaction," and why is it not a rollback?
A2: It is a NEW local transaction that semantically undoes a step that already
    committed (release the funds you reserved, cancel the order). A DB rollback
    erases an uncommitted change; a compensation cannot -- the forward step is
    already visible to other services -- so it must apply a real inverse action.

Q3: A compensating action may be retried after a coordinator crash or a timeout
    of unknown outcome. Why must it therefore be idempotent and retryable?
A3: Because the coordinator cannot always tell whether a compensation already
    ran. It may call it again. If the compensation converges on a known target
    state (e.g. "reserved := 0") rather than blindly repeating a raw delta,
    applying it once or five times yields the same result -- so a retry is safe.

Q4: A saga trades away which ACID guarantee, and what do you get for it?
A4: It gives up ATOMICITY across services (there is a window where some steps
    have committed and others have not). In exchange you get AVAILABILITY and no
    cross-service locking; consistency becomes eventual, restored by forward
    completion or by compensation.
*/


namespace curriculum {

// --- Domain state the saga mutates (one struct = the whole "distributed" world).
struct Ledger {
    long cash_available   = 10'000;
    long cash_reserved    = 0;
    long shares_available = 500;
    long shares_reserved  = 0;
    bool order_confirmed  = false;

    bool operator==(const Ledger& o) const {
        return cash_available == o.cash_available &&
               cash_reserved == o.cash_reserved &&
               shares_available == o.shares_available &&
               shares_reserved == o.shares_reserved &&
               order_confirmed == o.order_confirmed;
    }
};

// --- A saga step: a forward local transaction and its compensation.
struct Step {
    std::string name;
    std::function<bool()> forward;      // returns true if it committed
    std::function<void()> compensate;   // undoes a committed forward()
};

// Provided harness: builds the 3-leg trade saga. Not part of the exercise.
// The *_ok flags let a test force a chosen leg to fail. `log` (optional) records
// the order compensations ran so a test can check reverse ordering.
inline std::vector<Step> make_trade_saga(Ledger& L, long funds, long units,
                                         bool funds_ok, bool inventory_ok,
                                         bool confirm_ok,
                                         std::vector<std::string>* log = nullptr) {
    return {
        Step{"reserve funds",
             [&L, funds, funds_ok] {
                 if (!funds_ok || L.cash_available < funds) return false;
                 L.cash_available -= funds; L.cash_reserved += funds; return true;
             },
             [&L, funds, log] {
                 L.cash_reserved -= funds; L.cash_available += funds;
                 if (log) log->push_back("reserve funds");
             }},
        Step{"reserve inventory",
             [&L, units, inventory_ok] {
                 if (!inventory_ok || L.shares_available < units) return false;
                 L.shares_available -= units; L.shares_reserved += units; return true;
             },
             [&L, units, log] {
                 L.shares_reserved -= units; L.shares_available += units;
                 if (log) log->push_back("reserve inventory");
             }},
        Step{"confirm order",
             [&L, confirm_ok] {
                 if (!confirm_ok) return false;
                 L.order_confirmed = true; return true;
             },
             [&L, log] {
                 L.order_confirmed = false;
                 if (log) log->push_back("confirm order");
             }},
    };
}

// TODO(you): implement the orchestration-style saga.
//   1. Run each step's forward() in order.
//   2. If all succeed, return true.
//   3. On the first forward() that returns false, compensate the steps that
//      already committed, in REVERSE order, then return false. Do NOT compensate
//      the failed step (it never committed) or any later step (never ran).
// The stub below returns a wrong sentinel so the tests FAIL until you fix it.
inline bool run_saga(std::vector<Step>& steps, Ledger& state) {
    (void)steps;
    (void)state;
    return false;  // TODO(you): replace with the real forward/compensate loop
}

}  // namespace curriculum


// --- Tests: fail until run_saga is correct -----------------------------------
static void tests() {
    using namespace curriculum;

    // 1) Success path: all legs commit; ledger reflects a committed trade.
    {
        Ledger L;
        auto steps = make_trade_saga(L, /*funds=*/2'000, /*units=*/100,
                                     true, true, true);
        bool ok = run_saga(steps, L);
        assert(ok == true);
        assert(L.cash_available == 8'000 && L.cash_reserved == 2'000);
        assert(L.shares_available == 400 && L.shares_reserved == 100);
        assert(L.order_confirmed == true);
    }

    // 2) Rollback path: last leg fails; ledger restored to initial state.
    {
        Ledger L;
        const Ledger before = L;
        std::vector<std::string> comp_log;
        auto steps = make_trade_saga(L, 2'000, 100, true, true, /*confirm_ok=*/false,
                                     &comp_log);
        bool ok = run_saga(steps, L);
        assert(ok == false);
        assert(L == before);  // atomicity rebuilt: all-or-nothing
        // Compensations must run newest-committed-first.
        assert(comp_log.size() == 2);
        assert(comp_log[0] == "reserve inventory");
        assert(comp_log[1] == "reserve funds");
    }

    // 3) Middle failure: only the committed prefix is compensated.
    {
        Ledger L;
        const Ledger before = L;
        std::vector<std::string> comp_log;
        auto steps = make_trade_saga(L, 2'000, 100, true, /*inventory_ok=*/false,
                                     true, &comp_log);
        bool ok = run_saga(steps, L);
        assert(ok == false);
        assert(L == before);
        assert(comp_log.size() == 1);
        assert(comp_log[0] == "reserve funds");
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
